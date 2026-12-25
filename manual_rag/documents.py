"""Search and page access for every strategy, with one path check and one page numbering.

The check covers paths that a model passes to the store. It does not contain generated code,
which can open files itself: see `program`.
"""

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

SUFFIXES = (".pdf", ".docx", ".pptx", ".xlsx", ".txt", ".md")
_DASHES = "\u2010\u2011\u2013\u2212"
_TYPESET = re.compile(f"[{_DASHES}ﬀﬁﬂﬃﬄ]")


class DocumentAccessError(ValueError):
    """The requested file is missing, unsupported or outside the document root."""


class UnreadableDocumentError(Exception):
    """A document cannot be opened. Not a ValueError: a model cannot correct this.

    Without the file, the answer could be a wrong "not found".
    """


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
            if self._is_document(path.resolve())
        ]

    def load(self) -> None:
        """Read every document now, so an unreadable one stops the work before it starts."""
        for name in self.files():
            self._load(self._resolve(name))

    def search(
        self, query: str, limit: int | None = 20, *, regex: bool = False, context: int = 180
    ) -> list[Match]:
        """Return at most one match per page, in document order.

        A phrase is found even if a line ends inside it or inside a word of it. A hyphen in the
        text does not matter: "inflight" finds "in-flight", "navigation" finds "naviga-tion".
        """
        if not query.strip():
            raise ValueError("Search query is empty")
        pattern = re.compile(query if regex else _phrase(query.strip()), re.IGNORECASE)
        matches: list[Match] = []
        for name in self.files():
            for page in self._load(self._resolve(name)):
                text, extra = (page.text, []) if regex else _search_text(page.text)
                found = pattern.search(text)
                if not found:
                    continue
                # Include the whole glyph even if only part of a ligature matched.
                start = found.start() - bisect_right(extra, found.start())
                end = found.end() - bisect_left(extra, found.end())
                original = page.text[max(0, start - context) : end + context]
                # Tabs stay: an empty cell must not move a value to another column.
                snippet = re.sub(r"[^\S\t]+", " ", original).strip()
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

    def contains(self, path: str, page: int, quote: str) -> bool:
        """Compares words and numbers only: line breaks and quotation marks are often retyped."""
        wanted = _words_and_numbers(quote)
        return bool(wanted) and wanted in _words_and_numbers(self.read(path, page)[0].text)

    def _resolve(self, path: str) -> Path:
        # Paths come from a model. resolve() also follows symlinks and "..".
        resolved = (self.root / path).resolve()
        if not resolved.is_relative_to(self.root):
            raise DocumentAccessError(f"Path is outside the document root: {path}")
        if not self._is_document(resolved):
            raise DocumentAccessError(f"Not a readable document: {path}")
        return resolved

    def _is_document(self, resolved: Path) -> bool:
        return (
            resolved.is_relative_to(self.root)
            and resolved.is_file()
            and resolved.suffix.lower() in SUFFIXES
            and not resolved.name.startswith("~$")  # Office keeps these next to an open file
        )

    def _load(self, path: Path) -> tuple[Page, ...]:
        if path not in self._pages:
            try:
                texts = _extract(path)
            except Exception as error:  # every format has its own errors
                raise UnreadableDocumentError(f"Cannot read {path}: {error}") from error
            self._pages[path] = tuple(Page(i, text) for i, text in enumerate(texts, start=1))
        return self._pages[path]


def _extract(path: Path) -> list[str]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _pdf_pages(path)
    if suffix == ".docx":
        from docx import Document

        return ["\n".join(_blocks(Document(str(path))))]
    if suffix == ".pptx":
        from pptx import Presentation

        return ["\n".join(_shape_texts(slide.shapes)) for slide in Presentation(str(path)).slides]
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        workbook = load_workbook(path, data_only=True, read_only=True)
        try:
            return [
                "\n".join(
                    # Empty cells stay, or a value would move under the header of another column.
                    "\t".join("" if value is None else str(value) for value in row).rstrip("\t")
                    for row in sheet.iter_rows(values_only=True)
                )
                for sheet in workbook.worksheets
            ]
        finally:
            workbook.close()
    return [path.read_text(encoding="utf-8")]


def _pdf_pages(path: Path) -> list[str]:
    from pypdfium2 import PdfDocument

    with PdfDocument(path) as document:
        texts = [page.get_textpage().get_text_bounded() for page in document]
    # PDFium marks a hyphen at the end of a line with a control character.
    return [text.replace("\x02", "-").replace("\xad", "-") for text in texts]


def _search_text(text: str) -> tuple[str, list[int]]:
    """Return searchable text and the positions of added letters in that text."""
    extra: list[int] = []

    def expand(match: re.Match[str]) -> str:
        char = match.group()
        if not char.isalpha():
            return "-"
        letters = char.casefold()
        start = match.start() + len(extra)
        extra.extend(range(start + 1, start + len(letters)))
        return letters

    return _TYPESET.sub(expand, text), extra


def _phrase(query: str) -> str:
    query, _ = _search_text(query)
    # Only between words: the hyphen of "-11" or "OM-" is part of the word.
    words = re.split(r"(?<=[^\s-])(?:\s+(?=-\d)|[\s-]+(?=[^\s-]))", query)
    # Keep consecutive digits together: "15 min" must not match the range "1-5 min".
    return r"[\s-]+".join(
        r"(?:-\s*)?".join(map(re.escape, re.findall(r"\d+|.", word))) for word in words
    )


def _words_and_numbers(text: str) -> str:
    """Letters, digits, and the point and the minus that change a number: 1.5 is not 15."""
    text = re.sub(f"[{_DASHES}]", "-", unicodedata.normalize("NFKC", text).casefold())
    # Keep number boundaries even at either end of a quote: "500 ft" is not in "1500 ft".
    tokens = re.findall(r"(?:(?<![\w-])-)?\d+(?:[.,]\d+)*|[^\W\d_]+", text)
    return "".join(f" {token} " if token[-1].isdecimal() else token for token in tokens)


def _blocks(container) -> Iterator[str]:
    """Paragraphs and table rows in a DOCX document or cell, in reading order."""
    from docx.table import Table

    for block in container.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                yield "\t".join("\n".join(_blocks(cell)) for cell in row.cells)
        else:
            yield block.text


def _shape_texts(shapes: Iterable) -> Iterator[str]:
    for shape in shapes:
        if hasattr(shape, "shapes"):  # a group
            yield from _shape_texts(shape.shapes)
        elif shape.has_text_frame:
            yield shape.text
        elif getattr(shape, "has_table", False):
            for row in shape.table.rows:
                yield "\t".join(cell.text for cell in row.cells)
