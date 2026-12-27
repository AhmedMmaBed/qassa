"""Read an uploaded .xlsx or .csv sheet into rows keyed by canonical column names (Arabic or English headers)."""
import csv
import io
import zipfile

from apps.core.errors import DomainError

MAX_ROWS = 5000
MAX_COLS = 100
MAX_TEXT = 20_000_000                # characters in all cells: many cells may point at one long text, so the file itself can be small
MAX_UNPACKED = 150 * 1024 * 1024      # a small .xlsx can hold gigabytes: it is a zip file


def _norm(h) -> str:
    return " ".join(str(h or "").strip().lower().replace("_", " ").split())


def _first_rows(rows, limit) -> list[list]:
    """Rows up to the last filled one. Stops as soon as the sheet turns out too long, so a huge file is never read to its end."""
    out, filled, end, text = [], 0, 0, 0
    for r in rows:
        while r and r[-1] in (None, ""):
            r.pop()
        text += sum(len(c) + 4 if isinstance(c, str) else 12 for c in r if c is not None)
        if text > MAX_TEXT:
            raise DomainError(code="import_too_big")
        some = bool(r)
        filled += some
        if filled > limit + 1 or len(out) > 10 * limit + 1000:
            raise DomainError(code="import_too_many", details={"max": limit})
        out.append(r if some else [])
        end = len(out) if some else end
    return out[:end]


def read_table(upload, max_rows: int | None = None) -> list[list]:
    """The sheet as it is: a list of rows of raw cells, the header first."""
    name, limit = (upload.name or "").lower(), max_rows or MAX_ROWS
    raw = upload.read()
    if name.endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            if sum(x.file_size for x in zipfile.ZipFile(io.BytesIO(raw)).infolist()) > MAX_UNPACKED:
                raise DomainError(code="import_too_many", details={"max": limit})
            ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).worksheets[0]
        except DomainError:
            raise
        except Exception:
            raise DomainError(code="import_bad_file")
        table = _first_rows((list(r) for r in ws.iter_rows(values_only=True, max_col=MAX_COLS)), limit)
    elif name.endswith(".csv"):
        for enc in ("utf-8-sig", "cp1256"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise DomainError(code="import_bad_file")
        table = _first_rows((r[:MAX_COLS] for r in csv.reader(io.StringIO(text))), limit)
    else:
        raise DomainError(code="import_bad_file")
    while table and not any(c not in (None, "") for c in table[0]):
        table.pop(0)
    if not table:
        raise DomainError(code="import_empty")
    return table


def cell_text(v) -> str:
    """A cell as text: a barcode typed as a number keeps its digits, a date becomes YYYY-MM-DD."""
    if v is None:
        return ""
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10]
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
    return str(v).strip()


def read_rows(upload, aliases: dict[str, set[str]]) -> list[dict]:
    """aliases: canonical key -> accepted header spellings. Returns [{key: str value}] with the sheet's row number in '_row'."""
    table = read_table(upload)
    lookup = {_norm(a): key for key, names in aliases.items() for a in names | {key}}
    cols = {i: lookup[_norm(h)] for i, h in enumerate(table[0]) if _norm(h) in lookup}
    if not cols:
        raise DomainError(code="import_no_columns", details={"expected": sorted(aliases)})
    rows = []
    for n, r in enumerate(table[1:], start=2):
        row = {k: ("" if r[i] is None else (r[i].isoformat()[:10] if hasattr(r[i], "isoformat") else str(r[i]).strip()))
               for i, k in cols.items() if i < len(r)}
        if any(row.values()):
            row["_row"] = n
            rows.append(row)
    if len(rows) > MAX_ROWS:
        raise DomainError(code="import_too_many", details={"max": MAX_ROWS})
    return rows
