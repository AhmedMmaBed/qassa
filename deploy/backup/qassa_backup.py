#!/usr/bin/env python3
"""Back up KUW1: database and uploaded files, encrypted before they leave the server, to storage that refuses deletion.

  qassa-backup serve            the timetable (what the container runs)
  qassa-backup hourly           database only
  qassa-backup nightly          database and files, and once a week a trial restore
  qassa-backup predeploy        database and files, before a deployment
  qassa-backup trial            database and files, and a trial restore, now
  qassa-backup check-lock       prove that this server cannot delete a stored copy

Nothing unencrypted is written to disk except the throw-away database of a trial restore, deleted at the end.
The live database is only read. Messages hold sizes, counts of tables and results, never names or data.
"""
import base64, datetime as dt, fcntl, hashlib, json, os, re, secrets, shutil, signal, stat, subprocess, sys, tarfile, tempfile, time, urllib.request
from pathlib import Path

E = os.environ.get
WORK, MEDIA = Path(E("BACKUP_WORK", "/work")), Path(E("BACKUP_MEDIA", "/media"))
SHARED = Path(E("BACKUP_SHARED", "/trial"))     # all that the container running check_books can see: a socket, a question and an answer
KUWAIT = dt.timezone(dt.timedelta(hours=3))
# folder: days the storage refuses to delete or overwrite it. These are the bucket's lock rules, set by the owner's account and only repeated
# here: this server's key cannot read or change them, so every run tries to break one (see lock_holds). Lifecycle rules delete later than this.
LOCK_DAYS = {"hourly": 3, "daily": 8, "weekly": 32, "monthly": 370, "predeploy": 32}
LIMIT = 5 * 1000**3          # one upload; larger needs parts, and by then the files need another method
FILE_COLUMNS = (("payments_kycdocument", "file"), ("payments_gatewayaccount", "contract_file"),
                ("catalog_service", "image"), ("inventory_product", "image"), ("inventory_purchaseinvoicefile", "file"))

# Folders left out, with the columns that name their files: pictures sent to support. People are told that these are deleted 30 days after
# the ticket closes, and a copy here would stay for over a year. After a restore the picture is simply gone.
NOT_COPIED = {"support": ("platform_supportticket", "shot")}


class Failed(Exception):
    pass


def say(text):
    print(f"{dt.datetime.now(KUWAIT):%Y-%m-%d %H:%M:%S} {text}", flush=True)


def tail(source, n=300):
    """Tool errors can quote a row of data (`Key (phone)=...`, `COPY ...`), so only the first line of each message is kept."""
    lines = [l for l in (Path(source).read_text(errors="replace") if isinstance(source, Path) else source).splitlines() if re.search(r"error|fatal", l, re.I)]
    return re.sub(r'"[^"]*"|\([^)]*\)|\'[^\']*\'', "…", " / ".join(lines[-3:]))[:n]


# ---- reading the live database ----
class Snapshot:
    """One moment in time, shared by pg_dump and by the counts it is later compared with."""
    def __enter__(self):
        self.err = open(WORK / "psql.err", "w+")
        self.p = subprocess.Popen(["psql", "-XAtq", "-v", "ON_ERROR_STOP=1"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=self.err, text=True, bufsize=1)
        self.id = self.ask("begin transaction isolation level repeatable read read only; select pg_export_snapshot();")[0]
        return self

    def ask(self, sql):
        self.p.stdin.write(sql.rstrip().rstrip(";") + ";\n\\echo __end__\n"); self.p.stdin.flush()
        out = []
        for line in self.p.stdout:
            if line == "__end__\n":
                return out
            out.append(line.rstrip("\n"))
        raise Failed("database: " + tail(WORK / "psql.err"))

    def __exit__(self, *_):
        try:
            self.p.stdin.close(); self.p.wait(10)
        except Exception:
            self.p.kill()
        self.err.close()


def facts(ask):
    """Every table: rows, and a sum over the content that does not depend on the order."""
    names = ask("select format('%I.%I', schemaname, tablename) from pg_tables where schemaname not in ('pg_catalog','information_schema') order by 1;")
    out = {}
    for t in names:
        out[t] = ask(f"select count(*)||' '||coalesce(sum(hashtextextended(x::text,0)::numeric),0) from {t} x;")[0]
    # PostgreSQL prints a restored rule with its casts and brackets placed differently, so those are left out of the comparison
    same = lambda d: f"regexp_replace({d}, '::character varying|::text|[][()[:space:]]', '', 'g')"
    ours = "not in (select oid from pg_namespace where nspname like 'pg\\_%' or nspname='information_schema')"
    for k, name, text, where in (
            ("triggers", "concat(tgrelid::regclass,tgname,tgenabled)", "pg_get_triggerdef(oid)", "pg_trigger where not tgisinternal"),
            ("constraints", "concat(conrelid::regclass,conname,convalidated)", "pg_get_constraintdef(oid)", f"pg_constraint where conrelid<>0 and connamespace {ours}"),
            ("indexes", "concat(indexrelid::regclass,indisvalid)", "pg_get_indexdef(indexrelid)", f"pg_index where indrelid in (select oid from pg_class where relnamespace {ours})"),
            ("functions", "concat(proname,pg_get_function_identity_arguments(oid))", "coalesce(prosrc,'')", f"pg_proc where pronamespace {ours}")):
        out[k] = ask(f"select count(*)||' '||coalesce(sum(hashtextextended({name}||{same(text)},0)::numeric),0) from {where};")[0]
    out["sequences"] = str(sorted(ask("select schemaname||'.'||sequencename from pg_sequences;")))       # names: see behind()
    return out


# ---- encryption ----
def recipients():
    r = [x.strip() for x in re.split(r"[\s,]+", E("BACKUP_AGE_RECIPIENTS", "")) if x.strip()]
    if not r or not all(re.fullmatch(r"age1[a-z0-9]{50,}", x) for x in r):
        raise Failed("BACKUP_AGE_RECIPIENTS must hold public keys (age1...), never a secret key")
    return r


def one_time_key():
    """A key that exists only during this run, to open what was just written and compare. The owner's key is never on the server."""
    out = subprocess.run(["age-keygen"], capture_output=True, text=True, check=True).stdout
    secret = re.search(r"AGE-SECRET-KEY-\S+", out)[0]
    return re.search(r"age1\S+", out)[0], secret


def encrypt(write, target, public):
    """write(file) produces the plain content. Returns its size and hash; the disk only sees the encrypted form."""
    part = target.with_suffix(".part")
    cmd = ["age", "-o", str(part)] + [a for r in recipients() + [public] for a in ("-r", r)]
    age = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    tee = Tee(age.stdin)
    try:
        write(tee); age.stdin.close()
    except BaseException:
        age.kill(); age.wait(); part.unlink(missing_ok=True)
        raise
    if age.wait():
        part.unlink(missing_ok=True)
        raise Failed("encryption failed")
    part.rename(target)
    return tee.size, tee.hash.hexdigest()


class Tee:
    def __init__(self, to):
        self.to, self.size, self.hash = to, 0, hashlib.sha256()

    def write(self, b):
        self.to.write(b); self.size += len(b); self.hash.update(b)
        return len(b)

    def flush(self):
        pass


def opened(path, secret):
    """The decrypted content as a stream. The key goes through a pipe, not the command line or the disk."""
    r, w = os.pipe()
    os.write(w, secret.encode() + b"\n"); os.close(w)
    p = subprocess.Popen(["age", "-d", "-i", f"/dev/fd/{r}", str(path)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, pass_fds=[r])
    os.close(r)
    return p


def verify(path, secret, size, digest):
    p, h, n = opened(path, secret), hashlib.sha256(), 0
    while b := p.stdout.read(1 << 20):
        h.update(b); n += len(b)
    if p.wait() or n != size or h.hexdigest() != digest:
        raise Failed(f"{path.name}: what was written does not open to what was read")


# ---- making the copies ----
def dump_database(snapshot):
    def write(out):
        with open(WORK / "pg_dump.err", "w+") as err:
            p = subprocess.Popen(["pg_dump", "-Fc", "--no-owner", f"--snapshot={snapshot}"], stdout=subprocess.PIPE, stderr=err)
            try:
                while b := p.stdout.read(1 << 20):
                    out.write(b)
            except BaseException:
                p.kill(); p.wait()
                raise
            if p.wait():
                raise Failed("pg_dump: " + tail(WORK / "pg_dump.err"))
    return write


def media_files():
    def stop(e):
        raise e           # a folder that cannot be read is a failure, not an empty folder
    for d, dirs, names in os.walk(MEDIA, onerror=stop):
        if Path(d) == MEDIA:
            dirs[:] = [x for x in dirs if x not in NOT_COPIED]
        dirs.sort()
        for n in sorted(names):
            p = Path(d, n)
            if p.is_file() and not p.is_symlink():
                yield p


def pack_media(count):
    def write(out):
        with tarfile.open(fileobj=out, mode="w|") as t:
            for p in media_files():
                try:
                    t.add(p, arcname=str(p.relative_to(MEDIA)), recursive=False); count[0] += 1
                except FileNotFoundError:
                    pass          # deleted by a person this second; the trial restore reports it if the database still names it
    return write


def media_size():
    return sum(p.stat().st_size for p in media_files())


def room(needed):
    free = shutil.disk_usage(WORK).free
    keep = int(E("BACKUP_KEEP_FREE_GB", "5")) * 1000**3        # never fill the disk the salons work on
    if free - needed < keep:
        raise Failed(f"not enough disk: {free / 1e9:.1f} GB free, {needed / 1e9:.1f} GB needed, {keep / 1e9:.0f} GB stay untouched")


# ---- storage ----
def s3():
    import boto3
    from botocore.config import Config
    return boto3.client("s3", endpoint_url=E("BACKUP_S3_ENDPOINT") or None, region_name=E("BACKUP_S3_REGION") or "auto",
                        aws_access_key_id=E("BACKUP_S3_KEY_ID"), aws_secret_access_key=E("BACKUP_S3_KEY"),
                        config=Config(retries={"max_attempts": 6, "mode": "standard"}, connect_timeout=20, read_timeout=300,
                                      request_checksum_calculation="when_required", response_checksum_validation="when_required"))


def send(path, key):
    if path.stat().st_size > LIMIT:
        raise Failed(f"{path.name} is over 5 GB: the files need another method (see the document)")
    md5 = hashlib.md5()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            md5.update(b)
    with open(path, "rb") as f:
        store(key, f, md5)


def store(key, body, md5):
    """The storage compares the MD5 and refuses a damaged upload, and never replaces what is there."""
    c, b = s3(), E("BACKUP_S3_BUCKET")
    try:
        c.put_object(Bucket=b, Key=key, Body=body, ContentMD5=base64.b64encode(md5.digest()).decode(), IfNoneMatch="*")
    except Exception as e:        # an upload whose answer got lost is tried again by the library, and then finds itself there
        if error_code(e) not in (LOCKED, "PreconditionFailed") or c.head_object(Bucket=b, Key=key)["ETag"].strip('"') != md5.hexdigest():
            raise


LOCKED = "ObjectLockedByBucketPolicy"


def error_code(e):
    return getattr(e, "response", {}).get("Error", {}).get("Code", "")


def lock_holds(folder, stamp):
    """Store a small object beside the copies and try to destroy it with this server's own key. Returns what went wrong.
    Only the lock's own refusal counts: a key without the right to delete would say nothing about the lock."""
    c, bad = s3(), []
    at = {"Bucket": E("BACKUP_S3_BUCKET"), "Key": f"{folder}/{stamp}/lock-check"}
    store(at["Key"], b"check", hashlib.md5(b"check"))
    for name, attempt in (("overwritten", lambda: c.put_object(**at, Body=b"changed")), ("deleted", lambda: c.delete_object(**at))):
        try:
            attempt()
            bad.append(f"{folder}/ IS NOT LOCKED: a stored object was {name}")
        except Exception as e:
            if error_code(e) != LOCKED:
                bad.append(f"{folder}/: unclear whether it is locked ({error_code(e) or type(e).__name__})")
    return bad


# ---- trial restore ----
def trial(files, secret, expected, late_before):
    """Restore what was just encrypted into a new database that no network reaches. Returns (problems, seconds).
    The restore runs as an ordinary user, so nothing inside a copy can act as the database's administrator."""
    t0, bad = time.time(), []
    d = Path(tempfile.mkdtemp(prefix="trial-", dir=WORK)); d.chmod(0o700)
    base = {k: os.environ[k] for k in ("PATH", "LANG") if k in os.environ}      # these processes get no address, password or key
    # two sockets: ours in a folder nobody else sees, and one for check_books
    admin = base | {"PGHOST": str(d), "PGUSER": "trial_admin", "PGDATABASE": "postgres", "PGPASSWORD": secrets.token_urlsafe(32)}
    env = base | {"PGHOST": str(d), "PGUSER": "trial", "PGDATABASE": "trial", "PGPASSWORD": secrets.token_urlsafe(32)}
    run = lambda *a, env=env, **k: subprocess.run(a, env=env, check=True, capture_output=True, text=True, **k)
    try:
        (d / "pw").write_text(admin["PGPASSWORD"])
        run("initdb", "-D", str(d / "db"), "-U", "trial_admin", "-A", "scram-sha-256", f"--pwfile={d / 'pw'}", "--no-sync", "-E", "UTF8",
            "--locale=C.UTF-8", env=base)
        (d / "pw").unlink()
        # check_books: no password, but it can only read; everyone else needs a password that exists only during this run
        (d / "db/pg_hba.conf").write_text("local trial books trust\nlocal all books reject\nlocal all all scram-sha-256\n")
        run("pg_ctl", "-D", str(d / "db"), "-w", "-l", str(d / "log"), "-o",
            f"-k {d},{SHARED} -c listen_addresses='' -c fsync=off -c shared_buffers=128MB -c max_wal_size=512MB", "start", env=admin)
        run("psql", "-XAtq", "-v", "ON_ERROR_STOP=1", env=admin, input=f"""
            create role trial login password '{env["PGPASSWORD"]}';
            create role books login nosuperuser nocreatedb nocreaterole connection limit 5;
            grant pg_read_all_data to books; alter role books set default_transaction_read_only = on;
            create database trial owner trial template template0;""")
        p = opened(files["db"], secret)
        with open(d / "restore.err", "w+") as err:
            r = subprocess.run(["pg_restore", "-d", "trial", "--no-owner", "--no-acl", "--exit-on-error"], stdin=p.stdout, stderr=err, env=env)
        p.stdout.close()
        if p.wait() or r.returncode:
            raise Failed("the restore stopped: " + tail(d / "restore.err"))
        ask = lambda q: run("psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", q).stdout.splitlines()
        got = facts(ask)
        diff = sorted(k for k in expected.keys() | got.keys() if expected.get(k) != got.get(k))
        if diff:
            bad.append(f"{len(diff)} of {len(expected)} tables and rules differ from the live ones: " + ", ".join(diff[:5]))
        late = sorted(set(behind(ask)) - set(late_before))        # a table whose one row has a fixed number is behind in the live one too
        if late:
            bad.append(f"{len(late)} counters are behind their tables: " + ", ".join(late[:5]))
        if "media" in files:
            gone = missing(ask, files["media"], secret)
            if gone:
                bad.append(f"{gone} files the database names are not in the copy")
        if books_on():
            bad += books()
    finally:
        subprocess.run(["pg_ctl", "-D", str(d / "db"), "-m", "immediate", "-w", "stop"], env=base, capture_output=True)
        shutil.rmtree(d, ignore_errors=True)
    return bad, int(time.time() - t0)


def behind(ask):
    """Counters move while people work, whatever moment is copied, so they cannot be compared with the live ones. What matters is that
    none is behind the rows of its table: the next sale would get a number already used."""
    owned = ask("""select format('select %L where (select coalesce(max(%I),0) from %s) > (select case when is_called then last_value else last_value-1 end from %s)',
        d.objid::regclass, a.attname, d.refobjid::regclass, d.objid::regclass) from pg_depend d join pg_class c on c.oid=d.objid and c.relkind='S'
        join pg_attribute a on a.attrelid=d.refobjid and a.attnum=d.refobjsubid where d.deptype in ('a','i')""")
    return ask(" union all ".join(owned)) if owned else []


def missing(ask, path, secret):
    columns = set(ask("select table_name||'.'||column_name from information_schema.columns where table_schema='public'"))     # an older version may lack one
    named = {n for t, c in FILE_COLUMNS if f"{t}.{c}" in columns for n in ask(f"select {c} from {t} where {c}<>''")}
    p = opened(path, secret)
    with tarfile.open(fileobj=p.stdout, mode="r|") as t:
        have = {m.name for m in t}
    while p.stdout.read(1 << 20):
        pass
    if p.wait():
        raise Failed("the copy of the files does not open")
    return len(named - have)


def books_on():
    return bool(E("BACKUP_BOOKS"))


def books():
    """Ask the container that has the live version of Qassa to run check_books on the restored copy. Its result is compared with the last
    one: a restored table is already proven equal to the live one, so a difference between ledger and documents was there before."""
    ask, answer = SHARED / "books.ask", SHARED / "books.answer"
    answer.unlink(missing_ok=True); ask.write_text("trial")
    try:
        for _ in range(600):
            if answer.exists():
                break
            time.sleep(1)
        else:
            return ["check_books did not answer"]
    finally:
        ask.unlink(missing_ok=True)
    with open(os.open(answer, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:       # from another container: a plain file only
        text = f.read(200_000).decode(errors="replace") if stat.S_ISREG(os.fstat(f.fileno()).st_mode) else ""
    answer.unlink()
    agree, differ = len(re.findall(r": agrees$", text, re.M)), len(re.findall(r": \d+ differences$", text, re.M))
    if not agree + differ:
        return ["check_books could not run on the copy (is it the version the live site runs?): " + tail(text)]
    seen, now = state().get("books"), [agree, differ]
    say(f"check_books on the copy: {agree} companies agree, {differ} have differences")
    remember(books=now)
    return [f"check_books: {differ} companies with differences, {seen[1]} last time"] if seen and differ > seen[1] else []


# ---- reporting ----
def state():
    try:
        return json.loads((WORK / "state.json").read_text())
    except (FileNotFoundError, ValueError):
        return {}


def remember(**kw):
    s = state() | kw
    t = WORK / "state.tmp"; t.write_text(json.dumps(s)); t.rename(WORK / "state.json")


def ping(which, ok, text):
    """Tell the outside watcher. It also raises the alarm by itself when it hears nothing, so a dead server is noticed."""
    url = E(f"BACKUP_PING_{which.upper()}")
    if not url:
        return
    for i in range(4):
        try:
            return urllib.request.urlopen(urllib.request.Request(url.rstrip("/") + ("" if ok else "/fail"), data=text.encode()[:900]), timeout=15).close()
        except Exception:
            time.sleep(2 ** i)
    say("could not reach the watcher")


def folder_for(now):
    return "monthly" if now.day == 1 else "weekly" if now.weekday() == 4 else "daily"      # Friday


def backup(kind, with_trial=False):
    now, t0 = dt.datetime.now(KUWAIT), time.time()
    full = kind != "hourly"
    folder = kind if kind in ("hourly", "predeploy") else folder_for(now)
    last, bad, files = state().get("sizes", {}), [], {}
    public, secret = one_time_key()
    needed = 2 * last.get("db", 200_000_000) + (media_size() if full else 0) + (12 * last.get("db", 100_000_000) if with_trial else 0)
    room(needed)
    box = Path(tempfile.mkdtemp(prefix="run-", dir=WORK)); box.chmod(0o700)
    try:
        with Snapshot() as s:
            files["db"] = box / "db.dump.age"
            size, digest = encrypt(dump_database(s.id), files["db"], public)
            expected, late = (facts(s.ask), behind(s.ask)) if with_trial else ({}, [])
        verify(files["db"], secret, size, digest)
        sizes = {"db": size}
        if full:           # after the database, so every file the database names is already there
            files["media"], count = box / "media.tar.age", [0]
            size, digest = encrypt(pack_media(count), files["media"], public)
            verify(files["media"], secret, size, digest)
            sizes["media"] = size
        for k, n in sizes.items():
            if n < last.get(k, 0) * 0.5:
                bad.append(f"{k} is suspiciously small: {n / 1e6:.1f} MB, last time {last[k] / 1e6:.1f} MB")
        stamp = f"{now:%Y-%m-%dT%H%M%S}"
        for k, p in files.items():       # sent before the trial: a copy with a doubt is better than none
            send(p, f"{folder}/{stamp}/{p.name}")
        bad += lock_holds(folder, stamp)
        text = f"{kind}: " + ", ".join(f"{k} {n / 1e6:.1f} MB" for k, n in sizes.items()) + (f", {count[0]} files" if full else "")
        if with_trial:
            problems, secs = trial(files, secret, expected, late)
            bad += problems
            text += f"; trial restore of {sum('.' in k for k in expected)} tables in {secs} s: " + ("NOT the same" if problems else "the same")
            remember(trial=now.isoformat()) if not problems else None
        remember(sizes=last | sizes) if not bad else None
    finally:
        shutil.rmtree(box, ignore_errors=True)
    text += f"; took {time.time() - t0:.0f} s"
    if bad:
        raise Failed(text + ". PROBLEM: " + "; ".join(bad))
    return text


def job(kind, with_trial=False):
    watcher = "hourly" if kind == "hourly" else "nightly"
    WORK.mkdir(exist_ok=True)
    with open(WORK / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)           # one at a time
        for old in [*WORK.glob("run-*"), *WORK.glob("trial-*")]:      # left by a run that was cut off
            shutil.rmtree(old, ignore_errors=True)
        try:
            text, ok = backup(kind, with_trial), True
        except Failed as e:
            text, ok = f"{kind}: FAILED: {e}", False
        except Exception as e:                     # a library's message may hold an address: name the kind of error only
            code = e.cmd[0] if isinstance(e, subprocess.CalledProcessError) else error_code(e)
            text, ok = f"{kind}: FAILED: {type(e).__name__} {code}", False
    say(text)
    if kind != "predeploy" or not ok:              # a hand-made copy must not hide that the nightly one did not run
        ping(watcher, ok, text)
    if with_trial:
        ping("trial", ok, text)
    return ok


def check_lock():
    stamp, ok = f"{dt.datetime.now(KUWAIT):%Y-%m-%dT%H%M%S}", True
    for folder, days in LOCK_DAYS.items():
        bad = lock_holds(folder, stamp)
        ok = ok and not bad
        say("; ".join(bad) or f"{folder}/: refuses to overwrite and to delete (its rule should say {days} days)")
    return ok


def serve():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    recipients()
    hours = {int(h) for h in E("BACKUP_HOURS", "").split(",") if h.strip()}       # hourly copies; empty = none
    at_h, at_m = map(int, E("BACKUP_NIGHTLY_AT", "4:20").split(":"))
    say(f"nightly at {at_h}:{at_m:02d} Kuwait time; database also at: {sorted(hours) or 'no other hour'}")
    done = None
    while True:
        now = dt.datetime.now(KUWAIT); slot = now.strftime("%F %H:%M")
        if slot != done:
            if (now.hour, now.minute) == (at_h, at_m):
                done = slot
                last = state().get("trial")
                job("nightly", not last or now - dt.datetime.fromisoformat(last) > dt.timedelta(days=6, hours=12))
            elif now.minute == 7 and now.hour in hours:
                done = slot; job("hourly")
        time.sleep(20)


if __name__ == "__main__":
    os.umask(0o077)
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "serve":
        serve()
    elif cmd in ("hourly", "nightly", "predeploy"):
        sys.exit(not job(cmd))
    elif cmd == "trial":
        sys.exit(not job("nightly", True))
    elif cmd == "check-lock":
        sys.exit(not check_lock())
    else:
        sys.exit(__doc__)
