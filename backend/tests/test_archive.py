from datetime import date
from pathlib import Path
import runpy

import pytest


def test_archive_is_redacted_and_detects_tampering(tmp_path):
    tool = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/archive_audit.py"))
    destination = tmp_path / "archive"
    records = [("decision", {"at": 0, "trace_id": "abc", "prompt": "private"}),
               ("catalog", {"at": 1, "revision": 2, "instructions": "private"})]
    source = (destination, date(1970, 1, 1), "example", records)
    expected = tool["write_archive"](*source)
    assert expected["counts"] == {"decision": 1, "catalog": 1}
    assert tool["verify_archive"](destination) == expected
    with pytest.raises(ValueError):
        tool["write_archive"](*source)
    raw = destination / "events.jsonl"
    assert "private" not in raw.read_text()
    raw.write_text(raw.read_text().replace("abc", "def"))
    with pytest.raises(ValueError):
        tool["verify_archive"](destination)
