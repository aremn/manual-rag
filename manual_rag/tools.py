"""Tools exposed to the models. Arguments are validated before the store is called."""

import json
from dataclasses import asdict
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .answer import NOT_FOUND, Answer
from .documents import DocumentAccessError, DocumentStore

MAX_PAGES_PER_READ = 5
MAX_MATCHES = 20


class ListDocuments(BaseModel):
    """List the available documents."""

    # Without this, a broken search or read would pass as a request to list documents.
    model_config = ConfigDict(extra="forbid")


class Search(BaseModel):
    """Find pages containing a phrase. Case-insensitive, one match per page.

    Shows the first 20 pages. If `pages_found` is larger, search for a more specific phrase.
    """

    query: str = Field(min_length=2, description="Short key term, 1-3 words, not a question.")


class ReadPages(BaseModel):
    """Read the full text of a short page range found by search."""

    path: str = Field(description="Document path exactly as returned by search.")
    start: int = Field(ge=1)
    end: int = Field(ge=1, description=f"Inclusive. Read at most {MAX_PAGES_PER_READ} pages.")


Tool = ListDocuments | Search | ReadPages
TOOLS: dict[str, type[Tool]] = {
    "list_documents": ListDocuments,
    "search": Search,
    "read_pages": ReadPages,
}


def run_tool(tool: Tool, store: DocumentStore) -> str:
    """Run a tool. Bad requests are returned to the model as errors it can correct."""
    try:
        return json.dumps(_run(tool, store), ensure_ascii=False)
    except ValueError as error:  # includes DocumentAccessError
        return json.dumps({"error": str(error)}, ensure_ascii=False)


def run_named_tool(name: str, arguments: str, store: DocumentStore) -> str:
    if name not in TOOLS:
        return json.dumps({"error": f"Unknown tool: {name}"})
    try:
        tool = TOOLS[name].model_validate_json(arguments)
    except ValidationError as error:
        return json.dumps({"error": error.errors(include_url=False, include_context=False)})
    return run_tool(tool, store)


def check_citations(answer: Answer, store: DocumentStore) -> None:
    """Every quote must be on the page it is cited from, and only "not found" has no quote."""
    if not answer.citations and answer.answer != NOT_FOUND:
        raise ValueError(
            "An answer needs a citation. If the documents do not contain it, "
            f"answer exactly: {NOT_FOUND}"
        )
    if answer.citations and answer.answer == NOT_FOUND:
        raise ValueError("Either answer the question from the citations, or remove them.")
    for citation in answer.citations:
        if not store.contains(citation.path, citation.page, citation.quote):
            raise ValueError(
                f"This quote is not on page {citation.page} of {citation.path}: {citation.quote!r}. "
                "Copy one continuous passage from the page."
            )


def _run(tool: Tool, store: DocumentStore) -> Any:
    if isinstance(tool, ListDocuments):
        return {"documents": store.files()}
    if isinstance(tool, Search):
        matches = store.search(tool.query, limit=None)
        return {
            "pages_found": len(matches),
            "matches": [asdict(match) for match in matches[:MAX_MATCHES]],
        }
    if tool.end - tool.start >= MAX_PAGES_PER_READ:
        raise DocumentAccessError(f"Read at most {MAX_PAGES_PER_READ} pages at a time")
    return {"pages": [asdict(page) for page in store.read(tool.path, tool.start, tool.end)]}
