import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pytest

from translation_trial_gate import assess


def test_trial_requires_matching_inputs_and_no_critical_errors():
    rows = [
        dict(document=i, repeat=n, arm=arm, category=kind, source_sha256=str(i),
             prompt_sha256="same", actual_model=arm, approved=True, critical=0,
             omissions=0, translation_usd=cost, review_usd=0.1, retry_usd=0)
        for i, kind in enumerate(["short", "long", "code-table", "multilingual", "numeric"] * 3)
        for n in (1, 2) for arm, cost in (("old", 1), ("new", 0.5))
    ]
    assert assess(rows, "old", "new")["eligible_for_five_post_pilot"]
    rows[-1]["omissions"] = 1
    assert not assess(rows, "old", "new")["eligible_for_five_post_pilot"]
    rows[-1]["prompt_sha256"] = "different"
    with pytest.raises(ValueError):
        assess(rows, "old", "new")
