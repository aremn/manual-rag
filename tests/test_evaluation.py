import json

from manual_rag.answer import Answer, Citation
from manual_rag.evaluation import Example, evaluate, score


def test_repeated_citations_count_once():
    metrics = score([({2, 3}, [2, 2, 9]), ({5}, [])])
    assert (metrics.correct_pages, metrics.cited_pages, metrics.expected_pages) == (1, 2, 3)
    assert metrics.precision == 1 / 2
    assert metrics.recall == 1 / 3
    assert metrics.questions_hit == 1


def test_no_citations_is_zero_not_a_crash():
    assert score([({1}, [])]).precision == 0


def test_evaluate_writes_every_prediction(tmp_path):
    output = tmp_path / "out" / "predictions.jsonl"
    result = Answer(answer="a", citations=[Citation(path="m.pdf", page=2, quote="q")])
    metrics = evaluate([Example(question="q", expected_pages={2})], lambda _: result, output)
    assert metrics.precision == metrics.recall == 1
    assert json.loads(output.read_text(encoding="utf-8"))["citations"][0]["page"] == 2


def test_same_page_of_another_document_is_wrong(tmp_path):
    result = Answer(answer="a", citations=[Citation(path="b.pdf", page=2, quote="q")])
    example = Example(question="q", expected_pages={2}, path="a.pdf")
    assert evaluate([example], lambda _: result, tmp_path / "out.jsonl").precision == 0
