"""Structured strategy: every step is one parsed object holding a plan and the next action."""

from openai import OpenAI
from pydantic import BaseModel, Field

from .answer import NOT_FOUND, Answer
from .documents import DocumentStore
from .tools import ListDocuments, ReadPages, Search, run_tool

SYSTEM_PROMPT = """
You answer questions using ONLY the provided local documents.

Rules:
1) Work evidence first: Search -> ReadPages -> Answer.
2) Do several searches with synonyms and abbreviations when needed.
3) Never invent facts. If the documents do not contain the answer, say so.
4) Cite the document path and page for every factual claim.
5) Request only the pages you need.
"""


class NextStep(BaseModel):
    current_state: str = Field(description="Very short state summary.")
    remaining_steps: list[str] = Field(description="1-5 steps; the first one is executed now.")
    action: ListDocuments | Search | ReadPages | Answer


def answer(
    question: str, store: DocumentStore, *, client: OpenAI, model: str, max_steps: int = 12
) -> Answer:
    messages: list = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    for _ in range(max_steps):
        completion = client.chat.completions.parse(
            model=model, messages=messages, response_format=NextStep
        )
        message = completion.choices[0].message
        step = message.parsed
        if step is None:
            raise RuntimeError(f"Model returned no structured step: {message.refusal}")
        if isinstance(step.action, Answer):
            return step.action
        messages.append({"role": "assistant", "content": step.model_dump_json()})
        messages.append(
            {"role": "user", "content": f"Tool result:\n{run_tool(step.action, store)}"}
        )
    return Answer(answer=NOT_FOUND, citations=[])
