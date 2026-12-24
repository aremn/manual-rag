"""Tools exposed to the models. Arguments are validated before the store is called."""

import json
from dataclasses import asdict
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .documents import DocumentAccessError, DocumentStore

MAX_PAGES_PER_READ = 5


class ListDocuments(BaseModel):
    """List the available documents."""

    # Without this, a broken search or read would pass as a request to list documents.
    model_config = ConfigDict(extra="forbid")


class Search(BaseModel):
    """Find pages containing a phrase. Case-insensitive, one match per page."""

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


def _run(tool: Tool, store: DocumentStore) -> Any:
    if isinstance(tool, ListDocuments):
        return {"documents": store.files()}
    if isinstance(tool, Search):
        return {"matches": [asdict(match) for match in store.search(tool.query)]}
    if tool.end - tool.start >= MAX_PAGES_PER_READ:
        raise DocumentAccessError(f"Read at most {MAX_PAGES_PER_READ} pages at a time")
    return {"pages": [asdict(page) for page in store.read(tool.path, tool.start, tool.end)]}
