"""The only module that touches the file system.

Every strategy (ReAct, structured output, code generation) searches and reads through
`DocumentStore`, so path confinement and page numbering are the same for all of them.
"""

import re
from dataclasses import dataclass
from pathlib import Path

SUFFIXES = (".pdf", ".docx", ".pptx", ".xlsx", ".txt", ".md")


class DocumentAccessError(ValueError):
    """The requested file is missing, unsupported or outside the document root."""


@dataclass(frozen=True)
class Page:
    """A citable unit: a PDF page, a slide, a sheet, or a whole text document."""

    number: int
    text: str


@dataclass(frozen=True)
class Match:
    path: str
    page: int
    snippet: str


class DocumentStore:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise DocumentAccessError(f"Document root is not a folder: {root}")
        self._pages: dict[Path, tuple[Page, ...]] = {}

    def files(self) -> list[str]:
        return [
            path.relative_to(self.root).as_posix()
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and path.suffix.lower() in SUFFIXES
        ]

    def search(
        self, query: str, *, regex: bool = False, limit: int = 20, context: int = 180
    ) -> list[Match]:
        """Return at most one match per page, in document order."""
        if not query.strip():
            raise ValueError("Search query is empty")
        pattern = re.compile(query if regex else re.escape(query), re.IGNORECASE)
        matches: list[Match] = []
        for name in self.files():
            for page in self._load(self._resolve(name)):
                found = pattern.search(page.text)
                if not found:
                    continue
                start = max(0, found.start() - context)
                snippet = " ".join(page.text[start : found.end() + context].split())
                matches.append(Match(name, page.number, snippet))
                if len(matches) == limit:
                    return matches
        return matches

    def read(self, path: str, start: int, end: int | None = None) -> list[Page]:
        """Read an inclusive, 1-based page range."""
        end = start if end is None else end
        pages = self._load(self._resolve(path))
        if not 1 <= start <= end <= len(pages):
            raise DocumentAccessError(
                f"Pages {start}-{end} do not exist: {path} has {len(pages)} page(s)"
            )
        return list(pages[start - 1 : end])

    def _resolve(self, path: str) -> Path:
        # Paths come from a model. resolve() also follows symlinks and "..".
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            raise DocumentAccessError(f"Path is outside the document root: {path}")
        if not resolved.is_file() or resolved.suffix.lower() not in SUFFIXES:
            raise DocumentAccessError(f"Not a readable document: {path}")
        return resolved

    def _load(self, path: Path) -> tuple[Page, ...]:
        if path not in self._pages:
            texts = _extract(path)
            self._pages[path] = tuple(Page(i, text) for i, text in enumerate(texts, start=1))
        return self._pages[path]


def _extract(path: Path) -> list[str]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        return [page.extract_text() or "" for page in PdfReader(path).pages]
    if suffix == ".docx":
        from docx import Document

        return ["\n".join(p.text for p in Document(str(path)).paragraphs)]
    if suffix == ".pptx":
        from pptx import Presentation

        return [
            "\n".join(shape.text for shape in slide.shapes if shape.has_text_frame)
            for slide in Presentation(str(path)).slides
        ]
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(path, data_only=True, read_only=True)
        try:
            return [
                "\n".join(
                    "\t".join(str(value) for value in row if value is not None)
                    for row in sheet.iter_rows(values_only=True)
                )
                for sheet in workbook.worksheets
            ]
        finally:
            workbook.close()
    return [path.read_text(encoding="utf-8")]
