"""Reading and writing simple spreadsheets for the Admin page's imports and exports: Excel (.xlsx) and CSV.

An .xlsx file is a zip of XML files. Only what a plain table needs is read: the first worksheet, its text (shared or written in the
cell), numbers and true/false; a formula gives the value Excel saved with it. Nothing outside the Python standard library is
needed. The first row that has any text is the header; empty rows are skipped. Old .xls files are not read: save them as .xlsx or
.csv first.
"""
import csv
import io
import re
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

MAX_BYTES = 5 * 1024 * 1024
BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
MAX_ROWS = 5000
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}


class SheetError(ValueError):
    """The file cannot be read as a table; the message says why in plain words."""


def read_table(data: bytes, filename: str) -> list[dict]:
    """The rows of the file as dictionaries keyed by the header row's text (as written in the file)."""
    if len(data) > MAX_BYTES:
        raise SheetError(f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    name = (filename or "").lower()
    if name.endswith(".xls"):
        raise SheetError("Old Excel files (.xls) cannot be read. In Excel, use Save As and choose .xlsx, then upload that.")
    if name.endswith(".xlsx") or data[:2] == b"PK":
        rows = _xlsx_rows(data)
    elif name.endswith(".csv") or name.endswith(".txt"):
        rows = _csv_rows(data)
    else:
        raise SheetError("Upload an Excel file (.xlsx) or a CSV file (.csv).")
    rows = [[("" if v is None else v) for v in r] for r in rows]
    rows = [r for r in rows if any(str(v).strip() for v in r)]
    if not rows:
        raise SheetError("The file has no rows.")
    header = [str(v).strip() for v in rows[0]]
    if not any(header):
        raise SheetError("The first row should name the columns.")
    if len(rows) - 1 > MAX_ROWS:
        raise SheetError(f"The file has more than {MAX_ROWS} rows. Split it into smaller files.")
    out = []
    for r in rows[1:]:
        r = list(r) + [""] * (len(header) - len(r))
        out.append({h: (v.strip() if isinstance(v, str) else v) for h, v in zip(header, r) if h})
    return out


def _csv_rows(data: bytes) -> list[list]:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise SheetError("The CSV file is not in a text encoding that can be read. Save it as CSV UTF-8.")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(io.StringIO(text), dialect)]


def _col(ref: str) -> int:
    """Column index (0-based) from a cell reference such as AB12."""
    letters = re.match(r"[A-Z]+", ref.upper())
    if not letters:
        raise SheetError("The Excel file has a cell without a position.")
    n = 0
    for ch in letters.group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _text(node) -> str:
    """All the text runs inside a shared string or an inline string."""
    return "".join(t.text or "" for t in node.iter(f"{{{NS['m']}}}t"))


def _xlsx_rows(data: bytes) -> list[list]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise SheetError("The file is not a valid .xlsx file.")
    try:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = [_text(si) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
        sheet = _first_sheet(z, names)
        root = ET.fromstring(z.read(sheet))
    except (KeyError, ET.ParseError):
        raise SheetError("The Excel file could not be read. Open it in Excel and save it again as .xlsx.")
    rows = []
    for row in root.iter(f"{{{NS['m']}}}row"):
        cells = {}
        for c in row.findall("m:c", NS):
            ref, kind = c.get("r"), c.get("t", "n")
            v = c.find("m:v", NS)
            if kind == "s":
                value = shared[int(v.text)] if v is not None and v.text else ""
            elif kind == "inlineStr":
                node = c.find("m:is", NS)
                value = _text(node) if node is not None else ""
            elif kind == "b":
                value = v is not None and v.text == "1"
            elif kind in ("str", "e"):
                value = v.text if v is not None and v.text else ""
            else:
                value = _number(v.text) if v is not None and v.text else ""
            cells[_col(ref) if ref else len(cells)] = value
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return rows


def _first_sheet(z: zipfile.ZipFile, names: set) -> str:
    """The path of the workbook's first worksheet (by the workbook's own order, not by file name)."""
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    first = wb.find("m:sheets/m:sheet", NS)
    if first is not None and "xl/_rels/workbook.xml.rels" in names:
        rid = first.get(f"{{{NS['r']}}}id")
        for rel in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).findall("rel:Relationship", NS):
            if rel.get("Id") == rid:
                target = rel.get("Target", "").lstrip("/")
                path = target if target.startswith("xl/") else f"xl/{target}"
                if path in names:
                    return path
    sheets = sorted(n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
    if not sheets:
        raise SheetError("The Excel file has no worksheet.")
    return sheets[0]


def _number(text: str):
    try:
        f = float(text)
    except ValueError:
        return text
    return int(f) if f.is_integer() and abs(f) < 1e15 else f


# ------------------------------------------------------------------------------------------------ writing

def write_xlsx(sheet_name: str, header: list[str], rows: list[list], widths: list[int] | None = None) -> bytes:
    """A one-sheet .xlsx file: a bold header row, then the rows (text and numbers). Opens in Excel, LibreOffice and Google Sheets."""
    def cell(ref: str, v, style: int = 0) -> str:
        s = f' s="{style}"' if style else ""
        if isinstance(v, bool):
            return f'<c r="{ref}" t="b"{s}><v>{int(v)}</v></c>'
        if isinstance(v, (int, float)) and v == v:  # not NaN
            return f'<c r="{ref}"{s}><v>{v}</v></c>'
        text = BAD_XML.sub("", "" if v is None else str(v))  # characters XML cannot hold
        return f'<c r="{ref}" t="inlineStr"{s}><is><t xml:space="preserve">{escape(text)}</t></is></c>'

    def ref(col: int, row: int) -> str:
        letters = ""
        col += 1
        while col:
            col, rem = divmod(col - 1, 26)
            letters = chr(65 + rem) + letters
        return f"{letters}{row}"

    lines = [f'<row r="1">{"".join(cell(ref(i, 1), h, 1) for i, h in enumerate(header))}</row>']
    for n, r in enumerate(rows, start=2):
        lines.append(f'<row r="{n}">{"".join(cell(ref(i, n), v) for i, v in enumerate(r))}</row>')
    widths = widths or [max(10, min(40, len(str(h)) + 4)) for h in header]
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             f'<worksheet xmlns="{NS["m"]}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
             'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
             f'<cols>{cols}</cols><sheetData>{"".join(lines)}</sheetData></worksheet>')
    title = escape(re.sub(r"[\[\]:*?/\\]", " ", sheet_name)[:31] or "Sheet1", {'"': "&quot;"})
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '</Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{NS["rel"]}"><Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{NS["m"]}" xmlns:r="{NS["r"]}"><sheets><sheet name="{title}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{NS["rel"]}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '</Relationships>',
        "xl/styles.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<styleSheet xmlns="{NS["m"]}">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '</styleSheet>',
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, text in files.items():
            z.writestr(path, text)
    return buf.getvalue()
