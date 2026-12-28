"""Part of the upgrade rehearsal. `save` (old version): note its newest migrations. `back` (new version): undo everything after them.
    python manage.py shell < rehearsal_versions.py      with VERSIONS=save|back and VERSIONS_FILE"""
import json
import os
import sys

from django.db import connection
from django.db.migrations.executor import MigrationExecutor

path = os.environ["VERSIONS_FILE"]
ex = MigrationExecutor(connection)
if os.environ["VERSIONS"] == "save":
    json.dump([ex.loader.graph.leaf_nodes(), sorted(ex.loader.applied_migrations)], open(path, "w"))
elif os.environ.get("POSTGRES_PASSWORD") != "rehearsal-only":
    sys.exit("only on the rehearsal copy")
else:
    old, applied = ([tuple(x) for x in part] for part in json.load(open(path)))
    apps = {a for a, _ in old}
    targets = old + [(a, None) for a in sorted({a for a, _ in ex.loader.graph.leaf_nodes()} - apps)]
    plan = ex.migration_plan(targets)
    print(f"back: {len(plan)} migrations to undo, all backwards: {all(b for _, b in plan)}")
    ex.migrate(targets, plan)
    # a migration beside the old newest one, not after it, is still there: step under both, then come back up to the old one
    ex = MigrationExecutor(connection)
    for key in sorted(set(ex.loader.applied_migrations) - set(applied)):
        ex.migrate([p for p in ex.loader.graph.node_map[key].parents if p[0] == key[0]])
        ex = MigrationExecutor(connection)
        ex.migrate(old)
        ex = MigrationExecutor(connection)
        print("back: also undone", *key)
    print("back: same migrations as before:", set(ex.loader.applied_migrations) == set(applied))
    print("back: done")
