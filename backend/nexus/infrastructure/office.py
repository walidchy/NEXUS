"""The files of Word, Excel and PowerPoint: what is written in them, and a new letter or table of one's own.

Each is a zip with XML in it, so none of those programs is needed, and nothing in a file is run.
"""

import csv
import io
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import escape

READS = frozenset({".docx", ".xlsx", ".pptx"})
WRITES = frozenset({".docx", ".xlsx"})
# What a file may unpack to. A small zip can hold gigabytes of nothing.
_MOST = 60_000_000
_ROWS = 5000


class Unreadable(Exception):
    pass


# -- reading ---------------------------------------------------------------------------------------


def read(path: Path) -> str:
    """The words of a file, in the light Markdown a model writes itself: headings, lists, rows of a table."""
    parts = {".docx": _document, ".xlsx": _sheets, ".pptx": _slides}
    try:
        with zipfile.ZipFile(path) as held:
            if sum(part.file_size for part in held.infolist()) > _MOST:
                raise Unreadable(f"{path.name} is too large to read.")
            return "\n".join(parts[path.suffix.casefold()](held)).strip()
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, OSError, ValueError) as error:
        raise Unreadable(f"{path.name} could not be read. It may be damaged, or protected by a password.") from error


def _xml(held: zipfile.ZipFile, name: str) -> ElementTree.Element:
    raw = held.read(name)
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        # No Office program writes one. A file that does defines names that unpack to gigabytes, or point elsewhere.
        raise ValueError("a document type in an Office file")
    return ElementTree.fromstring(raw)  # noqa: S314


def _is(element: ElementTree.Element, name: str) -> bool:
    return element.tag.rpartition("}")[2] == name


def _all(element: ElementTree.Element, name: str) -> Iterator[ElementTree.Element]:
    return (part for part in element.iter() if _is(part, name))


def _attribute(element: ElementTree.Element | None, name: str) -> str:
    found = element.attrib if element is not None else {}
    return next((value for key, value in found.items() if key.rpartition("}")[2] == name), "")


def _words(paragraph: ElementTree.Element) -> str:
    said = []
    for part in paragraph.iter():
        if _is(part, "t"):
            said.append(part.text or "")
        elif _is(part, "tab"):
            said.append("\t")
        elif _is(part, "br"):
            said.append("\n")
    return "".join(said)


def _document(held: zipfile.ZipFile) -> Iterator[str]:
    body = next(_all(_xml(held, "word/document.xml"), "body"))
    for block in body:
        if _is(block, "p"):
            style = _attribute(next(_all(block, "pStyle"), None), "val")
            # "Heading1" in English, "Titre1" in French, "berschrift1" in German: the number is what counts.
            level = re.fullmatch(r"(?:heading|titre|.*schrift|ttulo|kop)(\d)", style, re.IGNORECASE)
            mark = "#" * int(level[1]) + " " if level else "- " if next(_all(block, "numPr"), None) is not None else ""
            words = _words(block)
            yield mark + words if words else ""
        elif _is(block, "tbl"):
            for row in _all(block, "tr"):
                yield " | ".join(" ".join(map(_words, _all(cell, "p"))).strip() for cell in _all(row, "tc"))
            yield ""


def _sheets(held: zipfile.ZipFile) -> Iterator[str]:
    names = set(held.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        shared = [_words(entry) for entry in _all(_xml(held, "xl/sharedStrings.xml"), "si")]
    targets = {_attribute(link, "Id"): _attribute(link, "Target") for link in _xml(held, "xl/_rels/workbook.xml.rels")}
    sheets = list(_all(_xml(held, "xl/workbook.xml"), "sheet"))
    for sheet in sheets:
        target = targets.get(_attribute(sheet, "id"), "").removeprefix("/").removeprefix("xl/")
        if f"xl/{target}" not in names:
            continue
        if len(sheets) > 1:
            yield f"# {_attribute(sheet, 'name')}"
        written = io.StringIO()
        table = csv.writer(written, lineterminator="\n")
        for count, row in enumerate(_all(_xml(held, f"xl/{target}"), "row")):
            if count >= _ROWS:
                break
            cells: list[str] = []
            for cell in _all(row, "c"):
                # Empty cells are left out of the file. The reference, like "D7", says where this one stands.
                place = _column(_attribute(cell, "r")) or len(cells) + 1
                cells += [""] * (place - 1 - len(cells))
                cells.append(_cell(cell, shared))
            table.writerow(cells)
        yield written.getvalue()


def _column(reference: str) -> int:
    number = 0
    for letter in re.sub(r"[^A-Z]", "", reference.upper()):
        number = number * 26 + ord(letter) - 64
    return number


def _cell(cell: ElementTree.Element, shared: list[str]) -> str:
    if _attribute(cell, "t") == "inlineStr":
        return _words(cell)
    value = next((part.text or "" for part in _all(cell, "v")), "")
    return shared[int(value)] if _attribute(cell, "t") == "s" and value else value


def _slides(held: zipfile.ZipFile) -> Iterator[str]:
    found = (re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name) for name in held.namelist())
    for name in sorted((match for match in found if match), key=lambda match: int(match[1])):
        yield f"# Slide {name[1]}"
        yield from filter(None, map(_words, _all(_xml(held, name[0]), "p")))
        yield ""


def ours(path: Path) -> bool:
    """Whether NEXUS wrote this file and nobody has saved it since: Word and Excel put their own name in it."""
    try:
        with zipfile.ZipFile(path) as held:
            return _MADE.encode() in held.read("docProps/app.xml")
    except (zipfile.BadZipFile, KeyError, OSError):
        return False


# -- writing ---------------------------------------------------------------------------------------

_MADE = "<Application>NEXUS</Application>"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
_LINKS = "http://schemas.openxmlformats.org/package/2006/relationships"
_OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_SHEET = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_KIND = "application/vnd.openxmlformats-officedocument"
_ARABIC = re.compile(r"[\u0600-\u06ff]")


def write(path: Path, text: str) -> bytes:
    """A letter for Word, or a table for Excel, from the text a model writes: light Markdown, or rows of CSV."""
    return _letter(text) if path.suffix.casefold() == ".docx" else _table(text)


def _zip(parts: dict[str, str]) -> bytes:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as packed:
        for name, content in parts.items():
            packed.writestr(name, _HEAD + content)
    return held.getvalue()


def _package(main: str, kind: str, more: dict[str, tuple[str, str]], links: str) -> dict[str, str]:
    """The parts every such file begins with: what each part is, and which one is the document."""
    listed = {main: kind, **{name: what for name, (what, _) in more.items()}}
    folder, _, name = main.rpartition("/")
    return {
        "[Content_Types].xml": f'<Types xmlns="{_TYPES}">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/docProps/app.xml" ContentType="{_KIND}.extended-properties+xml"/>'
        + "".join(f'<Override PartName="/{part}" ContentType="{_KIND}.{what}"/>' for part, what in listed.items())
        + "</Types>",
        "_rels/.rels": f'<Relationships xmlns="{_LINKS}"><Relationship Id="rId1" Type="{_OFFICE}/officeDocument" '
        f'Target="{main}"/><Relationship Id="rId2" Type="{_OFFICE}/extended-properties" Target="docProps/app.xml"/>'
        "</Relationships>",
        "docProps/app.xml": '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
        f'extended-properties">{_MADE}</Properties>',
        f"{folder}/_rels/{name}.rels": f'<Relationships xmlns="{_LINKS}">{links}</Relationships>',
        **{part: content for part, (_, content) in more.items()},
    }


def _style(name: str, title: str, size: int, before: int) -> str:
    return (
        f'<w:style w:type="paragraph" w:styleId="{name}"><w:name w:val="{title}"/><w:basedOn w:val="Normal"/>'
        f'<w:next w:val="Normal"/><w:pPr><w:keepNext/><w:spacing w:before="{before}" w:after="80"/></w:pPr>'
        f'<w:rPr><w:b/><w:bCs/><w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr></w:style>'
    )


_STYLES = (
    f'<w:styles xmlns:w="{_WORD}"><w:docDefaults><w:rPrDefault><w:rPr>'
    '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri" w:eastAsia="Calibri"/>'
    '<w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="140" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
    '</w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    + _style("Heading1", "heading 1", 36, 320)
    + _style("Heading2", "heading 2", 28, 260)
    + _style("Heading3", "heading 3", 24, 200)
    + "</w:styles>"
)


def _letter(text: str) -> bytes:
    # An empty line only parts two paragraphs. The space between them comes from the style.
    lines = text.replace("\r\n", "\n").strip("\n").replace("\n\n", "\n").split("\n")
    paragraphs = "".join(map(_paragraph, lines))
    body = (
        f'<w:document xmlns:w="{_WORD}"><w:body>{paragraphs}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1417" w:right="1417" w:bottom="1417" w:left="1417" w:header="708" w:footer="708" '
        'w:gutter="0"/></w:sectPr></w:body></w:document>'
    )
    kind = "wordprocessingml"
    link = f'<Relationship Id="rId1" Type="{_OFFICE}/styles" Target="styles.xml"/>'
    parts = _package(
        "word/document.xml",
        f"{kind}.document.main+xml",
        {"word/styles.xml": (f"{kind}.styles+xml", _STYLES)},
        link,
    )
    return _zip({**parts, "word/document.xml": body})


def _paragraph(line: str) -> str:
    heading = re.match(r"(#{1,3})\s+(.*)", line)
    point = re.match(r"\s*(?:[-*•]|(\d+[.)]))\s+(.*)", line)
    shape, words = "", line
    if heading:
        shape, words = f'<w:pStyle w:val="Heading{len(heading[1])}"/>', heading[2]
    elif point:
        # The mark is written, and not left to a numbering: whoever opens it sees what was asked for.
        shape = '<w:spacing w:after="60"/><w:ind w:left="567" w:hanging="283"/>'
        words = f"{point[1] or '•'}\t{point[2]}"
    leftwards = bool(_ARABIC.search(words))
    if leftwards:
        shape = shape.replace("<w:spacing", "<w:bidi/><w:spacing") if "<w:spacing" in shape else f"{shape}<w:bidi/>"
    runs = []
    for place, part in enumerate(re.split(r"\*\*(.+?)\*\*", words)):
        if part:
            looks = ("<w:b/><w:bCs/>" if place % 2 else "") + ("<w:rtl/>" if leftwards else "")
            inner = "<w:tab/>".join(
                f'<w:t xml:space="preserve">{escape(_clean(piece))}</w:t>' for piece in part.split("\t")
            )
            runs.append(f"<w:r>{f'<w:rPr>{looks}</w:rPr>' if looks else ''}{inner}</w:r>")
    return f"<w:p>{f'<w:pPr>{shape}</w:pPr>' if shape else ''}{''.join(runs)}</w:p>"


def _clean(text: str) -> str:
    """Without the few signs that no XML may hold."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text)


def _table(text: str) -> bytes:
    lines = text.replace("\r\n", "\n").strip("\n")
    mark = max(",;\t|", key=lines.partition("\n")[0].count)
    rows, widths = [], dict[int, int]()
    for number, row in enumerate(csv.reader(io.StringIO(lines), delimiter=mark, skipinitialspace=True), start=1):
        cells = "".join(_written(f"{_letters(place)}{number}", value.strip()) for place, value in enumerate(row, 1))
        rows.append(f'<row r="{number}">{cells}</row>')
        for place, value in enumerate(row, 1):
            widths[place] = max(widths.get(place, 10), min(60, len(value.strip()) + 2))
    columns = "".join(
        f'<col min="{place}" max="{place}" width="{width}" customWidth="1"/>' for place, width in widths.items()
    )
    sheet = (
        f'<worksheet xmlns="{_SHEET}">{f"<cols>{columns}</cols>" if columns else ""}'
        f"<sheetData>{''.join(rows)}</sheetData></worksheet>"
    )
    book = (
        f'<workbook xmlns="{_SHEET}" xmlns:r="{_OFFICE}"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/>'
        "</sheets></workbook>"
    )
    kind = "spreadsheetml"
    link = f'<Relationship Id="rId1" Type="{_OFFICE}/worksheet" Target="worksheets/sheet1.xml"/>'
    parts = _package(
        "xl/workbook.xml",
        f"{kind}.sheet.main+xml",
        {"xl/worksheets/sheet1.xml": (f"{kind}.worksheet+xml", sheet)},
        link,
    )
    return _zip({**parts, "xl/workbook.xml": book})


def _written(place: str, value: str) -> str:
    if not value:
        return ""
    # A number stays one, so it can be added up. What begins with zeros is a telephone number or a code.
    if re.fullmatch(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?", value):
        return f'<c r="{place}"><v>{value}</v></c>'
    if value.startswith("=") and len(value) > 1:
        return f'<c r="{place}"><f>{escape(_clean(value[1:]))}</f></c>'
    return f'<c r="{place}" t="inlineStr"><is><t xml:space="preserve">{escape(_clean(value))}</t></is></c>'


def _letters(number: int) -> str:
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters
