"""Excel workbooks (.xlsx) without Excel or any library: the first sheet's
cells from its XML, shared and inline strings, numbers, and date cells
(by their number format) turned from serials into dates."""

import io
import re
import zipfile
import xml.etree.ElementTree as ET
from typing import Dict, List, Set

from kit import ToolError

from ..dates import excel_serial

REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
DATE_IDS = set(range(14, 23)) | set(range(27, 37)) | set(range(45, 48)) | set(range(50, 59))
LIMIT = 80 << 20


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _xml(z: zipfile.ZipFile, name: str):
    info = z.getinfo(name)
    if info.file_size > LIMIT:
        raise ToolError(f"The workbook part {name} is too large to read ({info.file_size >> 20} MB).")
    data = z.read(name)
    if b"<!ENTITY" in data[:4096]:
        raise ToolError("The workbook declares XML entities; it is not a normal Excel file.")
    return ET.fromstring(data)


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter() if _local(t.tag) == "t")


def _col(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref or "")
    if not letters:
        return -1
    n = 0
    for ch in letters.group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _date_styles(z: zipfile.ZipFile) -> Set[int]:
    if "xl/styles.xml" not in z.namelist():
        return set()
    root = _xml(z, "xl/styles.xml")
    custom: Dict[int, str] = {}
    for el in root.iter():
        if _local(el.tag) == "numFmt":
            custom[int(el.get("numFmtId", "0"))] = el.get("formatCode", "")
    out: Set[int] = set()
    for el in root.iter():
        if _local(el.tag) != "cellXfs":
            continue
        for index, xf in enumerate(x for x in el if _local(x.tag) == "xf"):
            fid = int(xf.get("numFmtId", "0"))
            code = re.sub(r'"[^"]*"|\[[^\]]*\]', "", custom.get(fid, "")).lower()
            if fid in DATE_IDS or (re.search(r"[yd]", code) and not re.search(r"[0#?]", code)):
                out.add(index)
    return out


def _first_sheet(z: zipfile.ZipFile) -> str:
    book = _xml(z, "xl/workbook.xml")
    sheet = next((el for el in book.iter() if _local(el.tag) == "sheet"), None)
    if sheet is None:
        raise ToolError("The workbook has no sheets.")
    rid = sheet.get(REL)
    target = ""
    if "xl/_rels/workbook.xml.rels" in z.namelist():
        for rel in _xml(z, "xl/_rels/workbook.xml.rels").iter():
            if rel.get("Id") == rid:
                target = rel.get("Target", "")
    if not target:
        target = "worksheets/sheet1.xml"
    return target.lstrip("/") if target.startswith("/") else "xl/" + target


def read_xlsx(data: bytes) -> List[List]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ToolError("The file looks like a workbook but is not a readable .xlsx (zip) file.") from None
    with z:
        if "xl/workbook.xml" not in z.namelist():
            raise ToolError("The zip file is not an Excel workbook (.xlsx).")
        date1904 = any(_local(el.tag) == "workbookPr" and el.get("date1904") in ("1", "true")
                       for el in _xml(z, "xl/workbook.xml").iter())
        shared: List[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = [_text(si) for si in _xml(z, "xl/sharedStrings.xml") if _local(si.tag) == "si"]
        dates = _date_styles(z)
        sheet = _xml(z, _first_sheet(z))
        rows: List[List] = []
        for row in sheet.iter():
            if _local(row.tag) != "row":
                continue
            cells: Dict[int, object] = {}
            for i, c in enumerate(x for x in row if _local(x.tag) == "c"):
                col = _col(c.get("r", "")) if c.get("r") else i
                kind = c.get("t", "n")
                v = next((x.text for x in c if _local(x.tag) == "v"), None)
                if kind == "s" and v is not None:
                    value: object = shared[int(v)] if int(v) < len(shared) else ""
                elif kind == "inlineStr":
                    value = _text(c)
                elif kind in ("str", "e"):
                    value = v or ""
                elif kind == "b":
                    value = v == "1"
                elif v is None:
                    value = ""
                else:
                    try:
                        number = float(v)
                    except ValueError:
                        value = v
                    else:
                        style = int(c.get("s", "0"))
                        value = excel_serial(number, date1904) if style in dates and 1 < number < 2958466 else number
                cells[max(col, 0)] = value
            if cells:
                width = max(cells) + 1
                rows.append([cells.get(i, "") for i in range(width)])
        return rows
