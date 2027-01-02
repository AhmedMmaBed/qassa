"""The backup checks that every uploaded file the database names is in the copy. A new file column must be added to its list."""
import re
from pathlib import Path

import pytest
from django.apps import apps
from django.db.models import FileField

SCRIPT = Path(__file__).resolve().parents[2] / "deploy/backup/qassa_backup.py"


@pytest.mark.skipif(not SCRIPT.exists(), reason="only in a full checkout")
def test_every_file_column_is_checked():
    listed = re.search(r"FILE_COLUMNS = \((.*?)\)\)", SCRIPT.read_text(), re.S)[1]
    listed = set(re.findall(r'\("(\w+)", "(\w+)"', listed + ")"))
    real = {(m._meta.db_table, f.column) for m in apps.get_models() for f in m._meta.local_fields if isinstance(f, FileField)}
    left_out = set(re.findall(r'": \("(\w+)", "(\w+)"\)', re.search(r"NOT_COPIED = \{(.*?)\}", SCRIPT.read_text(), re.S)[1]))
    assert left_out == {("platform_supportticket", "shot")}      # a decision for each of them, not a way around the check
    assert listed | left_out == real and not listed & left_out
