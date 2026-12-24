"""Code generation strategy: the model writes a `solve` function that queries the store."""

import re

from openai import OpenAI

from .answer import NOT_FOUND, Answer
from .documents import DocumentStore
from .program import ProgramError, run_program
from .tools import check_citations

SYSTEM_PROMPT = f"""
You write Python that answers a question using ONLY local documents.

These functions are already in scope. Do not import them:
- search(query, limit=20) -> list of matches with .path, .page, .snippet
  Case-insensitive phrase search, one match per page.
- read(path, start, end) -> list of pages with .number, .text (1-based, inclusive)

Rules:
1) Search for SHORT, SPECIFIC terms (1-3 words) that name the subject of the question.
2) Run 3-5 searches with synonyms, abbreviations and document codes.
3) Do not filter pages by question words such as "purpose" or "explain".
4) Cite only pages that directly answer the question, at most 10.
5) Never invent facts. If nothing is found, return no citations and exactly this answer:
   {NOT_FOUND}

Return ONLY one Python code block defining:

    def solve(question: str) -> dict:
        return {{
            "answer": "...",
            "citations": [{{"path": "...", "page": 1, "quote": "..."}}],
        }}
"""


def extract_code(text: str) -> str:
    block = re.search(r"^```\w*\s*\n(.*?)^```", text, re.DOTALL | re.MULTILINE)
    return (block.group(1) if block else text).strip()


def answer(
    question: str, store: DocumentStore, *, client: OpenAI, model: str, max_steps: int = 3
) -> Answer:
    store.load()  # in the program, an unreadable file would look like a mistake of the model
    messages: list = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    for _ in range(max_steps):
        completion = client.chat.completions.create(model=model, messages=messages)
        text = completion.choices[0].message.content or ""
        try:
            result = Answer.model_validate(run_program(extract_code(text), question, store))
            check_citations(result, store)
            return result
        except (ProgramError, ValueError) as error:  # ValueError: the answer is not acceptable
            messages.append({"role": "assistant", "content": text})
            messages.append({"role": "user", "content": f"Fix this error:\n{error}"})
    return Answer(answer=NOT_FOUND, citations=[])
