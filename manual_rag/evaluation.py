"""Page-level retrieval metrics.

Free-text answers rarely match a reference word for word, so the evaluation scores what can be
checked exactly: whether the cited pages are the labelled ones.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from .answer import Answer


class Example(BaseModel):
    question: str
    expected_pages: set[int] = Field(min_length=1)
    path: str | None = Field(default=None, description="Needed if there are several documents.")


@dataclass(frozen=True)
class Metrics:
    questions: int
    correct_pages: int
    cited_pages: int
    expected_pages: int
    questions_hit: int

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


def score(rows: Iterable[tuple[set, Iterable]]) -> Metrics:
    """Micro-average over (expected, cited) pairs. Repeated citations of a page count once."""
    questions = correct = cited_total = expected_total = hit = 0
    for expected, cited in rows:
        unique = set(cited)
        overlap = len(expected & unique)
        questions += 1
        correct += overlap
        cited_total += len(unique)
        expected_total += len(expected)
        hit += overlap > 0
    return Metrics(questions, correct, cited_total, expected_total, hit)


def load_examples(path: Path) -> list[Example]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Example.model_validate_json(line) for line in lines if line.strip()]


def evaluate(examples: list[Example], ask: Callable[[str], Answer], output: Path) -> Metrics:
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with output.open("w", encoding="utf-8") as file:
        for example in examples:
            result = ask(example.question)
            if example.path is None:
                expected = example.expected_pages
                cited = {citation.page for citation in result.citations}
            else:
                expected = {(example.path, page) for page in example.expected_pages}
                cited = {(citation.path, citation.page) for citation in result.citations}
            rows.append((expected, cited))
            record = {
                "question": example.question,
                "expected_pages": sorted(example.expected_pages),
                "citations": [citation.model_dump() for citation in result.citations],
                "answer": result.answer,
            }
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()
    return score(rows)
