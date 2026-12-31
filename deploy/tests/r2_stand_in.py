"""An imitation of Cloudflare R2 for run_backup.sh: one bucket, with lock rules by folder as R2's documents describe them (409
ObjectLockedByBucketPolicy, checked before If-None-Match). No common imitation of S3 has these rules. It proves the script, not R2.
POST /-/<rule> stands for what the account's owner, or something going wrong, does."""
import hashlib, base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

BUCKET, objects = "copies", {}
locked, broken = {"hourly", "daily", "weekly", "monthly", "predeploy"}, set()


class R2(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def answer(self, status, body=b"", **headers):
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def error(self, status, code):
        self.answer(status, f"<Error><Code>{code}</Code></Error>".encode())

    def handle_any(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        bucket, _, key = unquote(urlsplit(self.path).path).lstrip("/").partition("/")
        if bucket == "-":
            rule, _, folder = key.partition("/")
            if rule in ("lock", "unlock"):
                (locked.add if rule == "lock" else locked.discard)(folder)
            elif rule == "allow-delete":
                broken.discard("forbid-delete")
            else:
                broken.add(rule)
            return self.answer(200)
        if bucket != BUCKET:
            return self.error(404, "NoSuchBucket")
        if self.command == "GET" and not key:
            rows = "".join(f"<Contents><Key>{k}</Key></Contents>" for k in sorted(objects))
            return self.answer(200, f"<ListBucketResult><IsTruncated>false</IsTruncated>{rows}</ListBucketResult>".encode())
        if self.command == "DELETE" and "forbid-delete" in broken:
            return self.error(403, "AccessDenied")
        if self.command in ("PUT", "DELETE") and key in objects and key.split("/")[0] in locked:
            return self.error(409, "ObjectLockedByBucketPolicy")
        if self.command == "DELETE":
            objects.pop(key, None)
            return self.answer(204)
        if self.command == "PUT":
            if key in objects and self.headers.get("If-None-Match") == "*":
                return self.error(412, "PreconditionFailed")
            md5 = hashlib.md5(body)
            if self.headers.get("Content-MD5", base64.b64encode(md5.digest()).decode()) != base64.b64encode(md5.digest()).decode():
                return self.error(400, "BadDigest")
            objects[key] = body
            if "lose-answer" in broken:
                broken.discard("lose-answer")
                return self.error(500, "InternalError")
            return self.answer(200, ETag=f'"{md5.hexdigest()}"')
        if key not in objects:
            return self.error(404, "NoSuchKey")
        self.answer(200, objects[key], ETag=f'"{hashlib.md5(objects[key]).hexdigest()}"')

    do_GET = do_HEAD = do_PUT = do_DELETE = do_POST = handle_any


ThreadingHTTPServer(("", 5000), R2).serve_forever()
