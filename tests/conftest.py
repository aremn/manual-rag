import pytest
from fpdf import FPDF

from manual_rag.documents import DocumentStore

PAGES = [
    "Contents. General rules and definitions.",
    "Fuel policy. Fuel must be checked before departure.",
    "Crew. The commander signs the fuel record.",
]


@pytest.fixture
def store(tmp_path):
    root = tmp_path / "manuals"
    root.mkdir()
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for text in PAGES:
        pdf.add_page()
        pdf.multi_cell(0, 10, text)
    pdf.output(str(root / "manual.pdf"))
    (tmp_path / "private.txt").write_text("fuel secret", encoding="utf-8")
    return DocumentStore(root)
