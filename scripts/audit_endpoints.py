#!/usr/bin/env python3
"""Static API authorization auditor for Qassa. Parses the URLconf + each view (AST) and emits a
per-endpoint matrix: path, methods, auth tier, per-method required permission, object-level flag."""
import ast
import glob
import os
import re

import pathlib
BK = str(pathlib.Path(__file__).resolve().parents[1] / 'backend')
URLS = os.path.join(BK, "qassa/urls.py")

# 1) alias -> module, and direct class imports, from urls.py
alias_mod = {}
direct_import_mod = {}  # ClassName -> module
for line in open(URLS):
    m = re.match(r"from (apps[\w.]+) import (\w+) as (\w+)", line)
    if m:
        alias_mod[m.group(3)] = m.group(1) + "." + m.group(2)
        continue
    m = re.match(r"from (apps[\w.]+) import (\w+)$", line.strip())
    if m:
        alias_mod[m.group(2)] = m.group(1) + "." + m.group(2)
        continue
    m = re.match(r"from (apps[\w.]+) import \(?([\w, \n]+)\)?", line)
    if m:
        mod = m.group(1)
        for c in re.findall(r"\w+", m.group(2)):
            direct_import_mod[c] = mod

def mod_to_path(mod):
    # apps.catalog.api.views -> backend/apps/catalog/api/views.py
    return os.path.join(BK, mod.replace(".", "/") + ".py")

# 2) routes: path(api + "....", X.View...) or path(api + "...", View...)
routes = []
src = open(URLS).read()
for m in re.finditer(r'path\(\s*api\s*\+\s*"([^"]+)"\s*,\s*(?:(\w+)\.)?(\w+)\.as_view', src):
    path, alias, cls = m.group(1), m.group(2), m.group(3)
    routes.append((path, alias, cls))

# 3) index all view classes across api modules
PERM_CLASSES = {}
class ViewInfo:
    def __init__(s): s.bases=[]; s.methods=[]; s.perms={}; s.allowany=False; s.noauth=False; s.platform=False; s.file=None
classes = {}  # (file, name) -> ViewInfo ; and name -> list
by_name = {}

def scan_file(path):
    try: tree = ast.parse(open(path).read())
    except Exception: return
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef): continue
        vi = ViewInfo(); vi.file = path
        vi.bases = [ast.unparse(b) for b in node.bases]
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name in ("get","post","put","patch","delete"):
                vi.methods.append(item.name.upper())
            if isinstance(item, ast.Assign):
                tgt = ast.unparse(item.targets[0])
                val = ast.unparse(item.value)
                if tgt == "required_permissions":
                    try: vi.perms = ast.literal_eval(item.value)
                    except Exception: vi.perms = {"?": val}
                if tgt == "permission_classes":
                    if "AllowAny" in val: vi.allowany = True
                    if "IsPlatformStaff" in val: vi.platform = True
                if tgt == "authentication_classes" and val in ("[]","()",):
                    vi.noauth = True
        classes[(path, node.name)] = vi
        by_name.setdefault(node.name, []).append(vi)

for f in (glob.glob(f"{BK}/apps/*/api/*.py") + glob.glob(f"{BK}/apps/*/api/**/*.py", recursive=True)
          + [f"{BK}/apps/core/api_import.py"]):
    scan_file(f)

def resolve(alias, cls):
    # prefer module from alias/direct import
    mod = alias_mod.get(alias) if alias else None
    if mod is None and cls in direct_import_mod:
        mod = direct_import_mod[cls]
    if mod:
        fp = mod_to_path(mod)
        if (fp, cls) in classes: return classes[(fp, cls)]
    # fallback by unique name
    cand = by_name.get(cls, [])
    return cand[0] if cand else None

def flatten(vi, seen=None):
    """Merge a view's own flags with those of its local base classes (AppView, PublicView, ...)."""
    if seen is None: seen = set()
    platform = vi.platform; allowany = vi.allowany; noauth = vi.noauth
    tenant = any("TenantAPIView" in b for b in vi.bases)
    appview = False
    for b in vi.bases:
        name = b.split("(")[0].strip()
        if name in ("AppView",): appview = True
        if name in by_name and name not in seen:
            seen.add(name)
            bt = by_name[name][0]
            p2,a2,n2,t2,app2 = flatten(bt, seen)
            platform = platform or p2; allowany = allowany or a2
            noauth = noauth or n2; tenant = tenant or t2; appview = appview or app2
    return platform, allowany, noauth, tenant, appview

def tier(vi):
    if vi is None: return "UNKNOWN"
    platform, allowany, noauth, tenant, appview = flatten(vi)
    if tenant: return "tenant"
    if appview: return "customer-app"
    if platform: return "platform"
    if allowany or noauth: return "public"
    if any("APIView" in b for b in vi.bases): return "authed"
    return "other"

rows = []
for path, alias, cls in sorted(routes):
    vi = resolve(alias, cls)
    t = tier(vi)
    methods = ",".join(sorted(set(vi.methods))) if vi and vi.methods else ("GET" if vi else "?")
    obj = bool(re.search(r"<[^>]+>", path))
    # per-method perms
    if vi and vi.perms:
        perms = "; ".join(f"{k}:{v}" for k,v in vi.perms.items())
    elif t == "tenant":
        perms = "(membership only)"
    elif t == "platform":
        perms = "(platform staff)"
    elif t == "public":
        perms = "(none — public)"
    else:
        perms = "—"
    rows.append((path, methods, t, perms, obj, cls))

# counts
from collections import Counter
tc = Counter(r[2] for r in rows)
print("TIER COUNTS:", dict(tc), "TOTAL", len(rows))
objpub = [r for r in rows if r[4] and r[2]=="public"]
print("PUBLIC OBJECT-LEVEL:", len(objpub))

# emit markdown
out = []
out.append("| # | Endpoint | Methods | Auth tier | Per-method permission | Obj |")
out.append("|---|---|---|---|---|---|")
for i,(path,methods,t,perms,obj,cls) in enumerate(rows,1):
    out.append(f"| {i} | `/api/v1/{path}` | {methods} | {t} | {perms} | {'yes' if obj else ''} |")
out_path = str(pathlib.Path(__file__).resolve().parents[1] / "docs/security/_api_matrix.md")
open(out_path, "w").write("\n".join(out))
print("rows:", len(rows))
