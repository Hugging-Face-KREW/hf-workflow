import pytest

from tools.translation_quality_harness import extract_html_main_text, markdown_doc, validate_review_spans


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
