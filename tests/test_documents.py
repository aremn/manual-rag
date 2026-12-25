import pytest
from docx import Document
from openpyxl import Workbook
from pptx import Presentation

from manual_rag.documents import DocumentAccessError, DocumentStore, UnreadableDocumentError
from manual_rag.tools import Search, run_tool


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


def test_text_in_tables_and_groups_is_found(tmp_path):
    document = Document()
    document.add_paragraph("before")
    document.add_table(rows=1, cols=2).cell(0, 1).text = "alpha limit"
    document.add_paragraph("after")
    document.save(str(tmp_path / "a.docx"))
    slides = Presentation()
    slide = slides.slides.add_slide(slides.slide_layouts[6])
    table = slide.shapes.add_table(1, 1, 0, 0, 9999, 9999).table
    table.cell(0, 0).text = "alpha in a table"
    slide.shapes.add_group_shape().shapes.add_textbox(0, 0, 9, 9).text_frame.text = "grouped beta"
    slides.save(str(tmp_path / "b.pptx"))
    store = DocumentStore(tmp_path)

    assert [match.path for match in store.search("alpha")] == ["a.docx", "b.pptx"]
    assert store.search("grouped beta")
    text = store.read("a.docx", 1)[0].text
    assert text.index("before") < text.index("alpha") < text.index("after")


def test_nested_docx_table_is_searchable_and_citable_in_reading_order(tmp_path):
    document = Document()
    cell = document.add_table(rows=1, cols=1).cell(0, 0)
    cell.text = "Before"
    nested = cell.add_table(rows=1, cols=2)
    nested.cell(0, 0).text = "Fuel reserve"
    nested.cell(0, 1).text = "45 min"
    cell.paragraphs[-1].text = "After"
    document.save(tmp_path / "manual.docx")
    store = DocumentStore(tmp_path)

    [match] = store.search("fuel reserve")
    assert (match.path, match.page) == ("manual.docx", 1)
    assert store.read("manual.docx", 1)[0].text == "Before\nFuel reserve\t45 min\nAfter"
    assert store.contains("manual.docx", 1, "Fuel reserve 45 min")


def test_link_to_a_file_outside_does_not_break_the_search(store):
    try:
        (store.root / "alias.txt").symlink_to(store.root.parent / "private.txt")
    except OSError:
        pytest.skip("Windows needs a privilege to create links")
    assert store.files() == ["manual.pdf"]
    assert store.search("fuel")


def test_phrase_is_found_across_a_line_break(tmp_path):
    (tmp_path / "a.txt").write_text("the minimum fuel\n  policy and pre-\nflight", encoding="utf-8")
    store = DocumentStore(tmp_path)
    assert store.search("fuel policy")
    assert store.search("pre-flight")
    assert store.search("preflight")
    assert not store.search("fuelpolicy")


@pytest.mark.parametrize(
    ("plain", "typeset"),
    [
        ("-20 C", "−20 C"),
        ("1-5 min", "1–5 min"),
        ("pre-flight", "pre‑flight"),
        ("pre-flight", "pre‐flight"),
        ("takeoff", "takeoﬀ"),
        ("profile", "proﬁle"),
        ("fuel flow", "fuel ﬂow"),
        ("official", "oﬃcial"),
        ("baffle", "baﬄe"),
    ],
)
def test_phrase_matches_typeset_text_in_either_direction(tmp_path, plain, typeset):
    (tmp_path / "plain.txt").write_text(plain, encoding="utf-8")
    (tmp_path / "typeset.txt").write_text(typeset, encoding="utf-8")
    store = DocumentStore(tmp_path)
    for query in (plain, typeset):
        assert [m.snippet for m in store.search(query, context=0)] == [plain, typeset]
    assert store.read("typeset.txt", 1)[0].text == typeset
    assert [m.path for m in store.search(plain, regex=True)] == ["plain.txt"]
    assert [m.path for m in store.search(typeset, regex=True)] == ["typeset.txt"]


def test_ligature_offsets_use_original_docx_text(tmp_path):
    text = "Oﬃcial proﬁle [pre-\nﬂight] (fuel)"
    document = Document()
    document.add_paragraph(text)
    document.save(tmp_path / "manual.docx")
    store = DocumentStore(tmp_path)

    assert store.search("preflight", context=0)[0].snippet == "pre- ﬂight"
    assert store.search("fuel", context=0)[0].snippet == "fuel"
    assert store.search("light", context=0)[0].snippet == "ﬂight"
    assert store.search("preflight", context=1)[0].snippet == "[pre- ﬂight]"
    assert store.search("off", context=0)[0].snippet == "Oﬃ"
    assert store.read("manual.docx", 1)[0].text == text


@pytest.mark.parametrize("interval", ["1-5", "1-\n5", "1–5"])
def test_search_does_not_join_the_ends_of_a_numeric_range(tmp_path, interval):
    (tmp_path / "range.txt").write_text(f"Wait {interval} min", encoding="utf-8")
    (tmp_path / "exact.txt").write_text("Wait 15 min", encoding="utf-8")
    store = DocumentStore(tmp_path)

    assert [m.path for m in store.search("wait 15 min")] == ["exact.txt"]
    assert [m.path for m in store.search("wait 1-5 min")] == ["range.txt"]


def test_a_hyphen_at_the_edge_of_a_query_is_literal(tmp_path):
    (tmp_path / "a.txt").write_text("from gate 11", encoding="utf-8")
    (tmp_path / "b.txt").write_text("see OM-A, -11 C", encoding="utf-8")
    store = DocumentStore(tmp_path)
    for query in ("OM-", "-11"):
        assert [match.path for match in store.search(query)] == ["b.txt"]
    assert not store.search("--")


def test_a_file_that_cannot_be_read_is_named(tmp_path):
    (tmp_path / "~$open.docx").write_bytes(b"lock")
    (tmp_path / "good.txt").write_text("fuel", encoding="utf-8")
    assert DocumentStore(tmp_path).files() == ["good.txt"]
    (tmp_path / "old.txt").write_bytes(b"-11\xb0C")
    with pytest.raises(UnreadableDocumentError, match="old.txt"):
        run_tool(Search(query="fuel"), DocumentStore(tmp_path))


def test_quote_is_compared_without_layout(store):
    assert store.contains("manual.pdf", 2, "Fuel must be\nchecked \u201cbefore\u201d departure")
    assert not store.contains("manual.pdf", 3, "checked before departure")
    assert not store.contains("manual.pdf", 2, "...")


def test_a_quote_with_another_number_is_not_accepted(tmp_path):
    (tmp_path / "a.txt").write_text("Fuel: 1.5 kg at\n-11 C, \N{MINUS SIGN}20 C", encoding="utf-8")
    store = DocumentStore(tmp_path)
    for quote in ("fuel 1.5 kg", "1.5 kg at -11 C", "-11 C, -20 C"):
        assert store.contains("a.txt", 1, quote)
    for quote in ("Fuel: 15 kg", "1.5 kg at 11 C", "11 C, -20 C", "Fuel: 1", "5 kg"):
        assert not store.contains("a.txt", 1, quote)


@pytest.mark.parametrize("dash", ["\u2010", "\u2011", "\u2013"])
def test_quotes_distinguish_negative_numbers_from_ranges(tmp_path, dash):
    document = Document()
    document.add_paragraph(f"Minimum temperature: {dash}20 C. Wait 1{dash}5 min.")
    document.save(tmp_path / "manual.docx")
    store = DocumentStore(tmp_path)

    assert store.contains("manual.docx", 1, "-20 C")
    assert not store.contains("manual.docx", 1, "20 C")
    assert store.contains("manual.docx", 1, "1-5 min")
    assert not store.contains("manual.docx", 1, "-5")
    assert not store.contains("manual.docx", 1, "15")


@pytest.mark.parametrize("minus", ["-", "−"])
def test_search_keeps_a_minus_inside_a_phrase(tmp_path, minus):
    (tmp_path / "a.txt").write_text("Temperature 11 C", encoding="utf-8")
    (tmp_path / "b.txt").write_text("Temperature\n-11 C", encoding="utf-8")
    assert [m.path for m in DocumentStore(tmp_path).search(f"temperature {minus}11 C")] == ["b.txt"]


def test_an_empty_cell_keeps_the_next_ones_in_their_columns(tmp_path):
    workbook = Workbook()
    workbook.active.append(["Aircraft", "Minimum", "Maximum"])
    workbook.active.append(["A320", None, 250])
    workbook.save(tmp_path / "a.xlsx")
    [page] = DocumentStore(tmp_path).read("a.xlsx", 1)
    assert page.text.splitlines()[1] == "A320\t\t250"
    [match] = DocumentStore(tmp_path).search("A320")
    assert match.snippet.endswith("A320\t\t250")
