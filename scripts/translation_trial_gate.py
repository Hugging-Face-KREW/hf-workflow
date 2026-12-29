"""Evaluate anonymized, paired human reviews without publishing or making API calls."""
import json
import math
import sys
from pathlib import Path


def assess(rows: list[dict], baseline: str, candidate: str) -> dict:
    pairs = {}
    categories = {}
    groups = {baseline: [], candidate: []}
    if len(groups) != 2:
        raise ValueError("Choose distinct arms")
    for row in rows:
        arm = row["arm"]
        if arm not in groups:
            continue
        key = (row["document"], row["repeat"])
        if row["repeat"] not in (1, 2) or arm in pairs.setdefault(key, {}):
            raise ValueError("Expected two unique runs per document")
        if type(row["approved"]) is not bool or type(row["critical"]) is not int or type(row["omissions"]) is not int:
            raise ValueError("A completed human review is required")
        if min(row["critical"], row["omissions"]) < 0:
            raise ValueError("Invalid error counts")
        for field in ("translation_usd", "review_usd", "retry_usd"):
            if not math.isfinite(row[field]) or row[field] < 0:
                raise ValueError("Missing or invalid cost")
        identity = (row["source_sha256"], row["prompt_sha256"], row["category"])
        if any(not value for value in identity) or not row["actual_model"]:
            raise ValueError("Missing model or snapshot identity")
        if categories.setdefault(row["document"], identity) != identity:
            raise ValueError("Inputs differ across arms or repeats")
        pairs[key][arm] = row
        groups[arm].append(row)

    if len(categories) != 15 or len(pairs) != 30 or any(len(pair) != 2 for pair in pairs.values()):
        raise ValueError("Require 15 paired articles repeated twice")
    if {value[2] for value in categories.values()} != {"short", "long", "code-table", "multilingual", "numeric"}:
        raise ValueError("Missing article category")
    stats = {}
    for arm, items in groups.items():
        approved = sum(item["approved"] for item in items)
        total = sum(item["translation_usd"] + item["review_usd"] + item["retry_usd"] for item in items)
        if not approved or not total:
            raise ValueError("No approved reviews or no recorded spend")
        stats[arm] = {"approved": approved, "cost_per_approval": total / approved}
    stats["eligible_for_five_post_pilot"] = (
        not any(r["critical"] or r["omissions"] for r in groups[candidate])
        and stats[candidate]["approved"] >= stats[baseline]["approved"]
        and stats[candidate]["cost_per_approval"] <= 0.8 * stats[baseline]["cost_per_approval"]
    )
    return stats


if __name__ == "__main__":
    print(json.dumps(assess(json.loads(Path(sys.argv[1]).read_text()), sys.argv[2], sys.argv[3]), indent=2))
