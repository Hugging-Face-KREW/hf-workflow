from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Callable


Runner = Callable[..., subprocess.CompletedProcess]
REPO_ROOT = Path(__file__).resolve().parents[2]


def _enabled(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _rubric_openai_required_enabled() -> bool:
    return _enabled("SEO_RUBRIC_OPENAI_REQUIRED") or _enabled("SEO_OPENAI_REQUIRED")


def _metadata_openai_required_enabled() -> bool:
    return _enabled("SEO_METADATA_OPENAI_REQUIRED")


def _openai_model() -> str:
    return os.getenv("OPENAI_MODEL", "")


def _quality_llm_judge_model() -> str:
    return os.getenv("LLM_JUDGE_MODEL", "gpt-5.6-luna")


def _source_url(post_path: Path) -> str:
    if not post_path.exists():
        return ""
    match = re.search(r'^source_url:\s*["\']?([^"\'\n]+)', post_path.read_text(), re.MULTILINE)
    return match.group(1).strip() if match else ""


def _target_hash(target_root: Path, file_path: str) -> str:
    target_path = target_root / file_path
    if not target_path.is_file():
        return ""

    return hashlib.sha256(target_path.read_bytes()).hexdigest()


def _quality_manifest(file_path: str, target_root: Path) -> str:
    source_url = _source_url(target_root / file_path)
    commit = os.getenv("HF_AGENT_REVIEW_HEAD_SHA", "")
    return (
        "source:\n"
        f"  url: {source_url}\n"
        "translation:\n"
        f"  file_path: {file_path}\n"
        f"  commit_sha: {commit}\n"
    )


def _write_metadata_error(
    *,
    path: Path,
    file_path: str,
    eval_json_path: Path,
    report_path: Path,
    returncode: int,
) -> None:
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "kind": "seo_metadata_suggestion",
                "status": "ERROR",
                "file_path": file_path,
                "source_eval": {
                    "report_path": str(report_path),
                    "eval_json_path": str(eval_json_path),
                },
                "candidate": {},
                "apply": {
                    "allowed": False,
                    "mode": "frontmatter_only",
                    "requires_human": True,
                },
                "needs_policy_decision": [],
                "warnings": ["metadata_suggestion_generation_failed"],
                "reason": f"metadata suggestion command exited with {returncode}",
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


def run_skill(
    *,
    skill: str,
    file_path: str,
    target_root: Path,
    report_path: Path,
    result_path: Path,
    runner: Runner = subprocess.run,
) -> int:
    report_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_manifest: Path | None = None

    if skill == "seo":
        eval_json_path = report_path.with_name("seo-eval.json")
        command = [
            "python3",
            "skills/seo/tools/seo_eval.py",
            "--file",
            file_path,
            "--target-root",
            str(target_root),
            "--output",
            str(report_path),
            "--json",
            str(eval_json_path),
        ]
        if _rubric_openai_required_enabled():
            command.extend(["--openai-required", "--openai-model", _openai_model()])
    elif skill == "quality":
        quality_eval_path = report_path.with_name("quality-eval.json")
        quality_comment_path = report_path.with_name("quality-pr-comment.md")
        source_segments_path = report_path.with_name("quality-source-segments.jsonl")
        target_segments_path = report_path.with_name("quality-target-segments.jsonl")
        mqm_judge_path = report_path.with_name("quality-mqm-judge.jsonl")
        metric_cache_path = report_path.with_name("quality-metric-cache.json")
        with tempfile.NamedTemporaryFile(
            mode="w",
            suffix=".yaml",
            delete=False,
            dir=report_path.parent,
        ) as handle:
            handle.write(_quality_manifest(file_path, target_root))
            temporary_manifest = Path(handle.name)
        command = [
            "python3",
            "skills/quality/tools/translation_quality_harness.py",
            "--manifest",
            str(temporary_manifest),
            "--target-root",
            str(target_root),
            "--output-md",
            str(report_path),
            "--output-json",
            str(quality_eval_path),
            "--output-pr-comment",
            str(quality_comment_path),
            "--output-source-segments",
            str(source_segments_path),
            "--output-target-segments",
            str(target_segments_path),
            "--output-mqm-judge-jsonl",
            str(mqm_judge_path),
            "--metric-cache",
            str(metric_cache_path),
            "--qe-metric",
            os.environ.get("QUALITY_QE_METRIC", "heuristic"),
            "--llm-judge-provider",
            os.environ.get("QUALITY_LLM_JUDGE_PROVIDER", "off"),
            "--llm-judge-model",
            _quality_llm_judge_model(),
            "--llm-judge-max-segments",
            os.environ.get("QUALITY_LLM_JUDGE_MAX_SEGMENTS", "0"),
            "--llm-judge-max-concurrency",
            os.environ.get("QUALITY_LLM_JUDGE_MAX_CONCURRENCY", "4"),
            "--fail-on-reject",
        ]
    else:
        raise ValueError(f"Unsupported skill: {skill}")

    try:
        completed = runner(command, cwd=REPO_ROOT, check=False)
    finally:
        if temporary_manifest:
            temporary_manifest.unlink(missing_ok=True)

    passed = completed.returncode == 0
    if skill == "seo":
        suggestion_path = report_path.with_name("metadata-suggestion.json")
        if eval_json_path.exists():
            metadata_command = [
                "python3",
                "skills/seo/tools/metadata_suggestion.py",
                "--file",
                file_path,
                "--target-root",
                str(target_root),
                "--eval-json",
                str(eval_json_path),
                "--output",
                str(suggestion_path),
                "--report-path",
                str(report_path),
            ]
            if _metadata_openai_required_enabled():
                metadata_command.extend(["--openai-required", "--openai-model", _openai_model()])
            metadata_completed = runner(
                metadata_command,
                cwd=REPO_ROOT,
                check=False,
            )
            if metadata_completed.returncode != 0 or not suggestion_path.exists():
                _write_metadata_error(
                    path=suggestion_path,
                    file_path=file_path,
                    eval_json_path=eval_json_path,
                    report_path=report_path,
                    returncode=metadata_completed.returncode,
                )
    result = {
        "conclusion": "pass" if passed else "fail",
        "file_path": file_path,
        "head_sha": os.getenv("HF_AGENT_REVIEW_HEAD_SHA", ""),
        "report_path": str(report_path),
        "skill": skill,
        "target_hash": _target_hash(target_root, file_path),
    }
    result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Run one existing PR review skill.")
    parser.add_argument("--skill", choices=["seo", "quality"], required=True)
    parser.add_argument("--file", required=True)
    parser.add_argument("--target-root", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--result-json", type=Path, required=True)
    args = parser.parse_args()
    return run_skill(
        skill=args.skill,
        file_path=args.file,
        target_root=args.target_root,
        report_path=args.report,
        result_path=args.result_json,
    )


if __name__ == "__main__":
    raise SystemExit(main())
