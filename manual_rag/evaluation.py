"""Page-level retrieval metrics.

Free-text answers rarely match a reference word for word, so the evaluation scores what can be
checked exactly: whether the cited pages are the labelled ones.
"""

import json
import posixpath
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from .answer import NOT_FOUND, Answer, NoAnswerError


class Example(BaseModel):
    question: str
    expected_pages: set[int] = Field(description="Empty if the documents do not answer it.")
    path: str | None = Field(default=None, description="Needed if there are several documents.")


@dataclass(frozen=True)
class Metrics:
    questions: int
    correct_pages: int
    cited_pages: int
    expected_pages: int
    questions_hit: int
    unanswerable: int
    declined: int

    @property
    def precision(self) -> float:
        return self.correct_pages / self.cited_pages if self.cited_pages else 0.0

    @property
    def recall(self) -> float:
        return self.correct_pages / self.expected_pages if self.expected_pages else 0.0

    def summary(self) -> dict[str, float | int]:
        return {
            **asdict(self),
            "precision": round(self.precision, 3),
            "recall": round(self.recall, 3),
        }


def score(rows: Iterable[tuple[set, Iterable, str]]) -> Metrics:
    """Micro-average over (expected, cited, answer). Repeated citations of a page count once.

    Questions the documents do not answer are counted apart: there is no page to find.
    """
    questions = correct = cited_total = expected_total = hit = unanswerable = declined = 0
    for expected, cited, answer in rows:
        if not expected:
            unanswerable += 1
            declined += answer == NOT_FOUND
            continue
        unique = set(cited)
        overlap = len(expected & unique)
        questions += 1
        correct += overlap
        cited_total += len(unique)
        expected_total += len(expected)
        hit += overlap > 0
    return Metrics(questions, correct, cited_total, expected_total, hit, unanswerable, declined)


def load_examples(path: Path) -> list[Example]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Example.model_validate_json(line) for line in lines if line.strip()]


def evaluate(examples: list[Example], ask: Callable[[str], Answer], output: Path) -> Metrics:
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with output.open("w", encoding="utf-8") as file:
        for example in examples:
            try:
                result = ask(example.question)
            except NoAnswerError:  # neither an answer nor a refusal
                result = Answer(answer="", citations=[])
            if example.path is None:
                expected = example.expected_pages
                cited = {citation.page for citation in result.citations}
            else:
                expected = {
                    (posixpath.normpath(example.path), page) for page in example.expected_pages
                }
                cited = {
                    (posixpath.normpath(citation.path), citation.page)
                    for citation in result.citations
                }
            rows.append((expected, cited, result.answer))
            record = {
                "question": example.question,
                "expected_pages": sorted(example.expected_pages),
                "citations": [citation.model_dump() for citation in result.citations],
                "answer": result.answer,
            }
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()
    return score(rows)
