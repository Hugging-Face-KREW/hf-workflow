import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import hashlib
import json

import pytest

from hf_agent.review_snapshot import verify


def test_source_drift_and_stale_head(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"

    def write(folder, source):
        folder.mkdir(exist_ok=True)
        (folder / "quality-source.snapshot").write_bytes(source)
        (folder / "quality-eval.json").write_text(json.dumps({"metadata": {
            "source_hash": hashlib.sha256(source).hexdigest(), "target_commit_sha": "head"
        }}))

    write(before, b"first")
    write(after, b"first")
    verify(before, after, "head")
    with pytest.raises(ValueError, match="Stale"):
        verify(before, after, "old")
    write(after, b"second")
    with pytest.raises(ValueError, match="changed"):
        verify(before, after, "head")
    assert "+second" in (after / "source.diff").read_text()
