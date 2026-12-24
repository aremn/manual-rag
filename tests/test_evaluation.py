import json

from manual_rag.answer import NOT_FOUND, Answer, Citation, NoAnswerError
from manual_rag.evaluation import Example, evaluate, score


def test_repeated_citations_count_once():
    metrics = score([({2, 3}, [2, 2, 9], "a"), ({5}, [], NOT_FOUND)])
    assert (metrics.correct_pages, metrics.cited_pages, metrics.expected_pages) == (1, 2, 3)
    assert metrics.precision == 1 / 2
    assert metrics.recall == 1 / 3
    assert metrics.questions_hit == 1


def test_no_citations_is_zero_not_a_crash():
    assert score([({1}, [], NOT_FOUND)]).precision == 0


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


def test_questions_without_an_answer_are_scored_by_the_refusal():
    metrics = score([({1}, [1], "a"), (set(), [], NOT_FOUND), (set(), [7], "a guess")])
    assert (metrics.unanswerable, metrics.declined) == (2, 1)
    assert (metrics.questions, metrics.precision) == (1, 1)


def test_a_failed_agent_did_not_refuse(tmp_path):
    def ask(question):
        raise NoAnswerError

    metrics = evaluate([Example(question="q", expected_pages=set())], ask, tmp_path / "out.jsonl")
    assert (metrics.unanswerable, metrics.declined) == (1, 0)


def test_two_spellings_of_a_path_are_one_document(tmp_path):
    result = Answer(answer="a", citations=[Citation(path="./a.pdf", page=2, quote="q")])
    example = Example(question="q", expected_pages={2}, path="a.pdf")
    assert evaluate([example], lambda _: result, tmp_path / "out.jsonl").precision == 1
