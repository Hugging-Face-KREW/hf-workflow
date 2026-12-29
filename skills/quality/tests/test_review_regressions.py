import json

import pytest

from tools.translation_quality_harness import (
    MetricConfig,
    align_segments,
    extract_html_main_text,
    markdown_doc,
    normalize_mqm_result,
    sentence_findings,
    source_units,
    validate_documents,
    validate_review_spans,
)


@pytest.mark.parametrize("original, translated, count", [
    ("Manage the guidelines.", "관리을 검토하고 지침를 씁니다.", 2),
    ("Paper and website", "[논문](https://example.org/a(b))와 웹사이트", 1),
    ("Paper and website", "[논문](https://example.org/a)과 웹사이트", 0),
    ("Review", "관리를 검토하고 지침을 씁니다.", 0),
    ("Text", "한글에 ошибка 혼입", 1),
    ("пример العربية हिन्दी", "예시 пример العربية हिन्दी", 0),
    ("Code", "예시 `관리을`", 0),
    ("1/300 of the cost", "비용의 300배", 1),
    ("1/300 of the cost", "비용의 300분의 1", 0),
    ("Continued pretraining", "파인튜닝", 1),
    ("Continued pretraining", "추가 사전 학습", 0),
])
def test_review_spans(original, translated, count):
    issues = []
    validate_review_spans(issues, markdown_doc(original), markdown_doc(translated))
    assert len(issues) == count


def test_body_only():
    text = extract_html_main_text(
        "<main><nav>Contents</nav><article><p>First</p><figcaption>Face</figcaption>"
        "<p>Last</p><div id='comments'>Comment</div></article>Related</main>"
    )
    assert [part.text for part in markdown_doc(text).segments] == ["First", "Face", "Last"]


def check(index, evidence, actor="preserved", coverage="complete", reason=""):
    return dict(id=index, evidence=evidence, actor=actor, coverage=coverage, reason=reason)


def test_actor_and_missing_middle_sentence_reach_quality_gate(tmp_path):
    source = "Color tells you about the booking. The deposit is refundable. You confirm."
    target = "엄마가 예약 사실을 알려 줍니다. 여러분이 확인합니다."
    pairs = align_segments(markdown_doc(source), markdown_doc(target))
    assert len(pairs) == 1
    checks = [
        check(1, "엄마가 예약 사실을 알려 줍니다.", "changed", reason="알린 주체가 Color에서 엄마로 바뀌었습니다."),
        check(2, "", "not_applicable", "missing", "보증금 환불 가능 안내가 빠졌습니다."),
        check(3, "여러분이 확인합니다."),
    ]
    raw = {"segment_id": pairs[0]["target_id"], "sentence_checks": checks, "errors": [],
           "terminology_review": {"status": "not_applicable", "unregistered_terms": []},
           "adequacy_score": 1.0, "technical_score": 1.0, "fluency_score": 1.0}
    result = normalize_mqm_result(raw, raw["segment_id"], [], source_text=source, target_text=target)
    assert result is not None
    for invalid in (checks[:1], [checks[0], checks[0], checks[2]]):
        assert normalize_mqm_result(dict(raw, sentence_checks=invalid), raw["segment_id"], [],
                                    source_text=source, target_text=target) is None
    fixture = tmp_path / "judge.jsonl"
    fixture.write_text(json.dumps(raw) + "\n")
    report = validate_documents(
        markdown_doc(target), markdown_doc(source),
        metric_config=MetricConfig(llm_judge_provider="fixture", llm_judge_fixture_path=fixture),
    )
    assert report["status"] == "reject"
    issues = [item for item in report["hard_failures"]
              if item["guide_rule"] in {"actor_changed", "sentence_omission"}]
    assert [(i["guide_rule"], i["severity"], i["source_span"]) for i in issues] == [
        ("actor_changed", "critical", "Color tells you about the booking."),
        ("sentence_omission", "critical", "The deposit is refundable."),
    ]
    assert issues[1]["target_span"] == ""


def test_merge_and_implicit_subject_are_allowed():
    text = "Color가 예약하고 결과를 알립니다."
    assert not sentence_findings([check(1, text), check(2, text)], "Color books. It reports.", text)


def test_partial_omission_and_abbreviations():
    original = "Dr. Lee tested v1.2. It runs offline and needs no account."
    assert len(source_units(original)) == 2
    errors = sentence_findings([check(1, "이 박사가 테스트했습니다."),
                                check(2, "오프라인 실행", coverage="partial", reason="계정 조건 누락")],
                               original, "이 박사가 테스트했습니다. 오프라인 실행")
    assert errors[0]["guide_rule"] == "sentence_omission"


@pytest.mark.parametrize("checks", [
    [], [check(1, "첫째"), check(1, "첫째")], [check(1, "첫째"), check(3, "둘째")],
    [check(1, "첫째"), check(2, "허위 인용")], [check(1, "첫째"), check(2, "둘째", "uncertain")],
])
def test_unverified_checks_are_incomplete(checks):
    with pytest.raises(ValueError):
        sentence_findings(checks, "First. Second.", "첫째 둘째")
