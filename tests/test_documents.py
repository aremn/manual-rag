import pytest
from docx import Document
from openpyxl import Workbook
from pptx import Presentation

from manual_rag.documents import DocumentAccessError, DocumentStore


def test_search_returns_the_real_pdf_pages(store):
    assert [(m.path, m.page) for m in store.search("FUEL")] == [
        ("manual.pdf", 2),
        ("manual.pdf", 3),
    ]


def test_search_limit_and_literal_query(store):
    assert len(store.search("fuel", limit=1)) == 1
    assert store.search("f.el") == []
    assert store.search("f.el", regex=True)


def test_read_returns_an_inclusive_range(store):
    pages = store.read("manual.pdf", 2, 3)
    assert [page.number for page in pages] == [2, 3]
    assert "before departure" in pages[0].text


@pytest.mark.parametrize(("start", "end"), [(0, 1), (3, 4), (3, 2)])
def test_missing_pages_are_an_error_not_a_nearby_page(store, start, end):
    with pytest.raises(DocumentAccessError):
        store.read("manual.pdf", start, end)


def test_paths_outside_the_root_are_rejected(store):
    private = store.root.parent / "private.txt"
    for path in ("../private.txt", str(private)):
        with pytest.raises(DocumentAccessError, match="outside"):
            store.read(path, 1)
    assert "private" not in " ".join(store.files())


def test_office_formats_have_citable_units(tmp_path):
    document = Document()
    document.add_paragraph("alpha in docx")
    document.save(str(tmp_path / "a.docx"))
    slides = Presentation()
    for title in ("intro", "alpha in pptx"):
        slides.slides.add_slide(slides.slide_layouts[5]).shapes.title.text = title
    slides.save(str(tmp_path / "b.pptx"))
    workbook = Workbook()
    workbook.active.append(["alpha in xlsx", 7])
    workbook.save(tmp_path / "c.xlsx")

    matches = DocumentStore(tmp_path).search("alpha")

    assert [(m.path, m.page) for m in matches] == [("a.docx", 1), ("b.pptx", 2), ("c.xlsx", 1)]
