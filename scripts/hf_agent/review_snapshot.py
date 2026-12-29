"""Reject stale source evidence before publishing a machine edit."""
import difflib
import hashlib
import json
import sys
from pathlib import Path


def verify(before: Path, after: Path, head: str) -> None:
    snapshots = []
    for directory in (before, after):
        metadata = json.loads((directory / "quality-eval.json").read_text())["metadata"]
        data = (directory / "quality-source.snapshot").read_bytes()
        if not data.strip() or hashlib.sha256(data).hexdigest() != metadata["source_hash"]:
            raise ValueError("Missing or invalid source snapshot")
        if directory == before and metadata["target_commit_sha"] != head:
            raise ValueError("Stale review SHA. Review the current revision again.")
        snapshots.append(data.decode().splitlines(keepends=True))
    if snapshots[0] != snapshots[1]:
        (after / "source.diff").write_text("".join(difflib.unified_diff(*snapshots, "review", "repair")))
        raise ValueError("Source changed during repair. Review the new source first.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
