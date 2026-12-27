"""Word, Excel and PowerPoint without those programs: what is read from their files, and what is written for them."""

import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from nexus.bootstrap import Nexus
from nexus.domain.plan import StepState
from nexus.infrastructure import documents, office
from tests.test_general_tools import use

LETTER = """# Broken heating

Dear Mr. **Alaoui**,

The heating <of the flat> has not worked & it is cold:

- since Monday
- all day

## بالعربية

السلام عليكم"""
WORD = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


@pytest.fixture
def free(nexus: Nexus) -> Nexus:
    nexus.settings.update({"trust": "full", "trust_chosen": True})
    return nexus


def packed(path: Path, **parts: str) -> Path:
    """A file as somebody else's program would leave it. `word__document` is `word/document.xml`."""
    with zipfile.ZipFile(path, "w") as held:
        for name, content in parts.items():
            held.writestr(name.replace("__", "/") + (".rels" if name.endswith("_rels__book") else ".xml"), content)
    return path


@pytest.mark.parametrize(("name", "text"), [("letter.docx", LETTER), ("table.xlsx", "a,b\n1,2")])
def test_every_part_of_a_file_is_named_and_there(name: str, text: str) -> None:
    """Word calls a file damaged when one part is missing from its lists. LibreOffice opened both when this was made."""
    with zipfile.ZipFile(io.BytesIO(office.write(Path(name), text))) as held:
        names = held.namelist()
        for part in names:
            ElementTree.fromstring(held.read(part))
        types = held.read("[Content_Types].xml").decode()
        assert all(f'PartName="/{part}"' in types for part in names if not part.endswith((".rels", "Types].xml")))
        for links in (part for part in names if part.endswith(".rels")):
            folder = links.partition("_rels/")[0]
            for target in re.findall(r'Target="([^"]+)"', held.read(links).decode()):
                assert folder + target in names


def test_a_letter_is_read_back_as_it_was_written(tmp_path: Path) -> None:
    path = tmp_path / "letter.docx"
    path.write_bytes(office.write(path, LETTER))
    read = office.read(path).splitlines()
    assert read[0] == "# Broken heating" and "Dear Mr. Alaoui," in read
    assert "The heating <of the flat> has not worked & it is cold:" in read
    assert "•\tsince Monday" in read and "## بالعربية" in read
    inside = zipfile.ZipFile(path).read("word/document.xml").decode()
    assert "<w:b/><w:bCs/></w:rPr><w:t" in inside, "the name is bold"
    assert inside.count("<w:bidi/>") == 2, "the two Arabic lines run from right to left"


def test_a_number_in_a_table_can_be_added_up(tmp_path: Path) -> None:
    path = tmp_path / "table.xlsx"
    path.write_bytes(office.write(path, "Month;Rent;Phone;Total\nMay;1200.5;0612345678;=B2*2\n\nJune;;x;\n"))
    inside = zipfile.ZipFile(path).read("xl/worksheets/sheet1.xml").decode()
    assert '<c r="B2"><v>1200.5</v></c>' in inside and '<c r="D2"><f>B2*2</f></c>' in inside
    assert '<c r="C2" t="inlineStr">' in inside, "a telephone number keeps its zero"
    assert office.read(path).splitlines()[:2] == ["Month,Rent,Phone,Total", "May,1200.5,0612345678,"]


def test_what_other_programs_wrote_is_read(tmp_path: Path) -> None:
    paragraph = "<w:p><w:pPr>{}</w:pPr><w:r><w:t>{}</w:t></w:r><w:r><w:t>{}</w:t></w:r></w:p>".format
    cell = "<w:tc><w:p><w:r><w:t>{}</w:t></w:r></w:p></w:tc>".format
    word = packed(
        tmp_path / "rapport.docx",
        word__document=f"<w:document {WORD}><w:body>"
        + paragraph('<w:pStyle w:val="Titre1"/>', "Rapport", " de stage")
        + paragraph("<w:numPr/>", "un", " point")
        + f"<w:tbl><w:tr>{cell('Mois')}{cell('Total')}</w:tr></w:tbl></w:body></w:document>",
    )
    assert office.read(word) == "# Rapport de stage\n- un point\nMois | Total"

    sheet = "<worksheet><sheetData><row>{}</row></sheetData></worksheet>".format
    book = tmp_path / "budget.xlsx"
    with zipfile.ZipFile(book, "w") as held:
        held.writestr(
            "xl/sharedStrings.xml", "<sst><si><t>Loyer</t></si><si><r><t>Cou</t></r><r><t>rses</t></r></si></sst>"
        )
        held.writestr(
            "xl/workbook.xml",
            '<workbook xmlns:r="r"><sheets><sheet name="Mai" r:id="b"/><sheet name="Juin" r:id="a"/></sheets></workbook>',
        )
        held.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="a" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="b" Target="/xl/worksheets/sheet2.xml"/></Relationships>',
        )
        held.writestr("xl/worksheets/sheet1.xml", sheet('<c r="A1" t="s"><v>1</v></c><c r="D1"><v>42</v></c>'))
        held.writestr("xl/worksheets/sheet2.xml", sheet('<c r="A1" t="s"><v>0</v></c>'))
    assert office.read(book).split() == ["#", "Mai", "Loyer", "#", "Juin", "Courses,,,42"]

    slide = "<p:sld xmlns:p='p' xmlns:a='a'><a:p><a:r><a:t>{}</a:t></a:r></a:p></p:sld>".format
    with zipfile.ZipFile(tmp_path / "talk.pptx", "w") as held:
        for number in (10, 2, 1):
            held.writestr(f"ppt/slides/slide{number}.xml", slide(f"page {number}"))
    assert office.read(tmp_path / "talk.pptx").split("\n\n") == [
        "# Slide 1\npage 1",
        "# Slide 2\npage 2",
        "# Slide 10\npage 10",
    ]
    title, passages = documents.read(book)
    assert title == "budget.xlsx" and "Courses" in " ".join(passage.body for passage in passages)


@pytest.mark.parametrize("inside", [None, '<!DOCTYPE d [<!ENTITY a "aaaa">]><d>&a;</d>', "<w:document", "<w:other/>"])
def test_a_file_that_is_damaged_or_plays_tricks_is_not_read(tmp_path: Path, inside: str | None) -> None:
    path = tmp_path / "x.docx"
    path.write_text("not a zip") if inside is None else packed(path, word__document=inside)
    with pytest.raises(office.Unreadable, match="could not be read"):
        office.read(path)


async def test_a_document_is_made_read_and_taken_back(free: Nexus, home: Path) -> None:
    path = home / "Documents" / "letter.docx"
    made = await use(free, "files.write", path="Documents/letter.docx", text=LETTER)
    assert made.state is StepState.DONE and office.ours(path)
    read = await use(free, "files.read", path="Documents/letter.docx")
    assert "Dear Mr. Alaoui," in read.told
    # Its own work can be written again. The text of a model comes whole.
    more = await use(free, "files.write", path="Documents/letter.docx", text="Thank you", mode="append")
    assert more.state is StepState.DONE and office.read(path).endswith("Thank you")
    tool = free.registry.get("files.write")
    await tool.undo(more.data["undo"], free.box)
    assert not office.read(path).endswith("Thank you")
    await tool.undo(made.data["undo"], free.box)
    assert not path.exists()


async def test_a_document_of_somebody_else_is_never_written_over(free: Nexus, home: Path) -> None:
    path = packed(home / "Documents" / "thesis.docx", word__document=f"<w:document {WORD}><w:body/></w:document>")
    before = path.read_bytes()
    for mode in ("create", "replace", "append"):
        step = await use(free, "files.write", path="Documents/thesis.docx", text="x", mode=mode)
        assert step.state is StepState.FAILED and "Choose another name" in str(step.error)
    assert path.read_bytes() == before


async def test_a_file_that_is_no_text_is_not_made_of_text(free: Nexus, home: Path) -> None:
    step = await use(free, "files.write", path="Desktop/letter.pdf", text="Dear Sir")
    assert step.state is StepState.FAILED and "Use .docx for a document" in str(step.error)
    assert not (home / "Desktop" / "letter.pdf").exists()
