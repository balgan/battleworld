"""Standard-library writers for the office file formats Battleworld plants on file shares.

    write_docx  WordprocessingML (.docx): headings, runs, lists, tables, signature blocks, header/footer
    write_xlsx  SpreadsheetML (.xlsx): typed cells, number formats, frozen header, autofilter, formulas
    write_pdf   PDF 1.4 text documents using the standard 14 fonts (no embedding), FlateDecode streams
    write_text / write_csv / write_zip / gzip_bytes helpers

Everything is deterministic: the same arguments always produce the same bytes (zip member times come from
the ``created`` argument, never from the clock). No third-party packages are used.

Documents are described with a small block vocabulary shared by the .docx and .pdf writers, so one piece of
content can be rendered to either format:

    H("Scope", 2)                       heading, level 1-3
    P("text") / P(["plain ", B("bold"), I(" italic")])
    BUL([...]) / NUM([...])             bullet and numbered lists (items are text or run lists)
    TABLE(header, rows, widths=None)    grid table with a shaded header row
    KV([("To", "..."), ...])            label/value lines (memo headers, form fields)
    SIG([{"org":..., "name":..., "title":..., "date":..., "signed": True}])
    CARD("Title", [(label, value)...])  boxed card (insurance cards, ID copies)
    CODE("monospaced text"), RULE(), SPACER(pts), PB() page break, STAMP("PAID")
"""
import csv
import datetime as dt
import gzip
import hashlib
import io
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET

__all__ = [
    "H", "P", "B", "I", "BUL", "NUM", "TABLE", "KV", "SIG", "CARD", "CODE", "RULE", "SPACER", "PB", "STAMP",
    "Cell", "Money", "Pct", "Bold", "Formula", "col_letter",
    "docx_bytes", "xlsx_bytes", "pdf_bytes", "csv_bytes", "zip_bytes", "gzip_bytes",
    "write_docx", "write_xlsx", "write_pdf", "write_text", "write_csv", "write_zip",
    "validate_docx", "validate_xlsx", "validate_pdf", "validate_zip", "validate_file",
    "ooxml_text", "pdf_text",
]


# ============================================================================ block vocabulary
def B(text):
    return (str(text), "b")


def I(text):  # noqa: E743
    return (str(text), "i")


def H(text, level=1):
    return {"t": "h", "text": str(text), "level": max(1, min(3, int(level)))}


def P(text="", align=None, size=None, style=None, indent=0, keep=False, color=None):
    """Paragraph. ``text`` is a string or a list of runs (strings or (text, fmt) with fmt letters b/i/u/c)."""
    return {"t": "p", "runs": _runs(text), "align": align, "size": size, "style": style, "indent": indent,
            "keep": keep, "color": color}


def BUL(items, level=0):
    return {"t": "bul", "items": [_runs(i) for i in items], "level": level}


def NUM(items):
    return {"t": "num", "items": [_runs(i) for i in items]}


def TABLE(header, rows, widths=None, size=None, borders=True, bold_last=False):
    return {"t": "table", "header": list(header) if header else None, "rows": [list(r) for r in rows],
            "widths": widths, "size": size, "borders": borders, "bold_last": bold_last}


def KV(pairs, label_width=1.15):
    return {"t": "kv", "pairs": [(str(k), _runs(v)) for k, v in pairs], "label_width": label_width}


def SIG(parties, style="contract"):
    return {"t": "sig", "parties": list(parties), "style": style}


def CARD(title, pairs, footer=None, width=0.72):
    return {"t": "card", "title": str(title), "pairs": [(str(k), str(v)) for k, v in pairs], "footer": footer,
            "width": width}


def CODE(text):
    return {"t": "code", "text": str(text)}


def RULE():
    return {"t": "rule"}


def SPACER(pts=8):
    return {"t": "spacer", "pts": pts}


def PB():
    return {"t": "pb"}


def STAMP(text, color="B42318"):
    return {"t": "stamp", "text": str(text), "color": color}


def _runs(text):
    if text is None:
        return [("", "")]
    if isinstance(text, (str, int, float)):
        return [(str(text), "")]
    if isinstance(text, tuple) and len(text) == 2 and isinstance(text[1], str) and set(text[1]) <= set("biuc"):
        return [(str(text[0]), text[1])]
    out = []
    for r in text:
        if isinstance(r, (tuple, list)):
            out.append((str(r[0]), r[1] if len(r) > 1 else ""))
        else:
            out.append((str(r), ""))
    return out


def _plain(runs):
    return "".join(t for t, _ in runs)


# ============================================================================ shared helpers
_ILLEGAL_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_NUMERIC = re.compile(r"^\(?[-+]?\$?\s?[\d,]+(\.\d+)?\s?%?\)?$")


def _x(s):
    s = _ILLEGAL_XML.sub("", str(s))
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _xa(s):
    return _x(s).replace('"', "&quot;")


def _as_dt(v):
    if isinstance(v, dt.datetime):
        return v.replace(microsecond=0, tzinfo=None)
    if isinstance(v, dt.date):
        return dt.datetime(v.year, v.month, v.day, 9, 0, 0)
    if isinstance(v, str):
        return _as_dt(dt.datetime.fromisoformat(v))
    raise TypeError("created must be a date or datetime")


def _hex(color, default="1F3864"):
    c = (color or default).lstrip("#").upper()
    return c if re.match(r"^[0-9A-F]{6}$", c) else default


def _lighten(hexcolor, amount):
    c = _hex(hexcolor)
    parts = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join("%02X" % int(round(p + (255 - p) * amount)) for p in parts)


def zip_bytes(entries, when):
    """Deterministic zip. ``entries`` is a list of (name, bytes) or (name, bytes, datetime)."""
    when = _as_dt(when)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for entry in entries:
            name, data = entry[0], entry[1]
            stamp = _as_dt(entry[2]) if len(entry) > 2 and entry[2] else when
            zi = zipfile.ZipInfo(name, date_time=(max(1980, stamp.year), stamp.month, stamp.day, stamp.hour,
                                                  stamp.minute, stamp.second - stamp.second % 2))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 0
            zi.external_attr = 0
            z.writestr(zi, data if isinstance(data, bytes) else str(data).encode("utf-8"))
    return buf.getvalue()


def gzip_bytes(data, when, name=""):
    """Deterministic gzip (fixed mtime, optional original file name in the header)."""
    buf = io.BytesIO()
    stamp = _as_dt(when)
    epoch = int((stamp - dt.datetime(1970, 1, 1)).total_seconds())
    with gzip.GzipFile(filename=name, mode="wb", fileobj=buf, compresslevel=9, mtime=epoch) as g:
        g.write(data)
    return buf.getvalue()


def _write(path, data):
    with open(str(path), "wb") as fh:
        fh.write(data)
    return len(data)


# ============================================================================ DOCX
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_WML = "application/vnd.openxmlformats-officedocument.wordprocessingml."
_SML = "application/vnd.openxmlformats-officedocument.spreadsheetml."
_ODR = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"


def _w_text(text):
    """Run content: text with tabs and line breaks converted to their elements."""
    out = []
    for i, line in enumerate(str(text).split("\n")):
        if i:
            out.append("<w:br/>")
        for j, seg in enumerate(line.split("\t")):
            if j:
                out.append("<w:tab/>")
            if seg:
                out.append('<w:t xml:space="preserve">%s</w:t>' % _x(seg))
    return "".join(out)


def _w_run(text, fmt="", size=None, color=None):
    rpr = ""
    if "c" in fmt:
        rpr += '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/>'
    if "b" in fmt:
        rpr += "<w:b/>"
    if "i" in fmt:
        rpr += "<w:i/>"
    if color:
        rpr += '<w:color w:val="%s"/>' % color
    if size:
        rpr += '<w:sz w:val="%d"/><w:szCs w:val="%d"/>' % (int(size * 2), int(size * 2))
    if "u" in fmt:
        rpr += '<w:u w:val="single"/>'
    return "<w:r>%s%s</w:r>" % ("<w:rPr>%s</w:rPr>" % rpr if rpr else "", _w_text(text))


def _w_p(runs, style=None, align=None, numid=None, ilvl=0, keep=False, before=None, after=None, indent=0,
         border=False, shade=None, size=None, color=None, fmt_all=""):
    ppr = ""
    if style:
        ppr += '<w:pStyle w:val="%s"/>' % style
    if keep:
        ppr += "<w:keepNext/>"
    if numid is not None:
        ppr += '<w:numPr><w:ilvl w:val="%d"/><w:numId w:val="%d"/></w:numPr>' % (ilvl, numid)
    if border:
        ppr += '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="A6A6A6"/></w:pBdr>'
    if shade:
        ppr += '<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % shade
    if before is not None or after is not None:
        ppr += "<w:spacing%s%s/>" % (' w:before="%d"' % before if before is not None else "",
                                     ' w:after="%d"' % after if after is not None else "")
    if indent:
        ppr += '<w:ind w:left="%d"/>' % int(indent)
    if align:
        ppr += '<w:jc w:val="%s"/>' % {"justify": "both"}.get(align, align)
    body = "".join(_w_run(t, f + fmt_all, size, color) for t, f in runs if t != "")
    return "<w:p>%s%s</w:p>" % ("<w:pPr>%s</w:pPr>" % ppr if ppr else "", body)


def _auto_widths(header, rows, ncols):
    widths = []
    for c in range(ncols):
        longest = len(str(header[c])) if header and c < len(header) else 4
        for r in rows[:60]:
            if c < len(r):
                cell = r[c]
                longest = max(longest, len(_plain(_runs(cell)) if not isinstance(cell, str) else cell))
        widths.append(max(5, min(42, longest)) + 2)
    return widths


def _w_table(block, text_width, header_fill, cell_size):
    header, rows = block.get("header"), block["rows"]
    ncols = max([len(header or [])] + [len(r) for r in rows] + [1])
    rel = block.get("widths") or _auto_widths(header, rows, ncols)
    rel = list(rel) + [rel[-1]] * (ncols - len(rel))
    total = float(sum(rel[:ncols]))
    tw = [max(360, int(text_width * w / total)) for w in rel[:ncols]]
    tw[-1] += text_width - sum(tw)
    size = block.get("size") or cell_size
    borders = block.get("borders", True)
    out = ['<w:tbl><w:tblPr><w:tblStyle w:val="%s"/><w:tblW w:w="%d" w:type="dxa"/>' %
           ("TableGrid" if borders else "TableNormal", text_width)]
    if borders:
        edge = '<w:%s w:val="single" w:sz="4" w:space="0" w:color="A6A6A6"/>'
        out.append("<w:tblBorders>%s</w:tblBorders>" % "".join(edge % e for e in
                                                               ("top", "left", "bottom", "right", "insideH", "insideV")))
    out.append('<w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="40" w:type="dxa"/>'
               '<w:left w:w="100" w:type="dxa"/><w:bottom w:w="40" w:type="dxa"/><w:right w:w="100" w:type="dxa"/>'
               '</w:tblCellMar><w:tblLook w:val="04A0" w:firstRow="1" w:lastRow="0" w:firstColumn="0" '
               'w:lastColumn="0" w:noHBand="0" w:noVBand="1"/></w:tblPr>')
    out.append("<w:tblGrid>%s</w:tblGrid>" % "".join('<w:gridCol w:w="%d"/>' % w for w in tw))

    def row(cells, is_header=False, bold=False):
        xml = ["<w:tr>"]
        if is_header:
            xml.append("<w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>")
        else:
            xml.append("<w:trPr><w:cantSplit/></w:trPr>")
        for c in range(ncols):
            val = cells[c] if c < len(cells) else ""
            runs = _runs("" if val is None else val)
            text = _plain(runs)
            tcpr = '<w:tcW w:w="%d" w:type="dxa"/>' % tw[c]
            if is_header:
                tcpr += '<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % header_fill
            align = "right" if (not is_header and _NUMERIC.match(text.strip() or "x")) else None
            para = _w_p(runs, align=align, before=0, after=0, size=size,
                        color="FFFFFF" if is_header else None, fmt_all="b" if (is_header or bold) else "")
            xml.append("<w:tc><w:tcPr>%s</w:tcPr>%s</w:tc>" % (tcpr, para))
        xml.append("</w:tr>")
        return "".join(xml)

    if header:
        out.append(row(header, is_header=True))
    for i, r in enumerate(rows):
        out.append(row(r, bold=block.get("bold_last") and i == len(rows) - 1))
    out.append("</w:tbl>")
    return "".join(out)


def _w_plain_table(cells_xml, widths, borders=False, fill=None):
    """A one-row helper table: ``cells_xml`` is a list of cell bodies (already paragraphs)."""
    out = ['<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/>' % sum(widths)]
    if borders:
        edge = '<w:%s w:val="single" w:sz="8" w:space="0" w:color="7F7F7F"/>'
        out.append("<w:tblBorders>%s</w:tblBorders>" % "".join(edge % e for e in ("top", "left", "bottom", "right")))
    out.append('<w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="60" w:type="dxa"/>'
               '<w:left w:w="120" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/><w:right w:w="120" w:type="dxa"/>'
               "</w:tblCellMar></w:tblPr>")
    out.append("<w:tblGrid>%s</w:tblGrid><w:tr>" % "".join('<w:gridCol w:w="%d"/>' % w for w in widths))
    for body, w in zip(cells_xml, widths):
        tcpr = '<w:tcW w:w="%d" w:type="dxa"/>' % w
        if fill:
            tcpr += '<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % fill
        out.append("<w:tc><w:tcPr>%s</w:tcPr>%s</w:tc>" % (tcpr, body))
    out.append("</w:tr></w:tbl>")
    return "".join(out)


def _docx_body(title, blocks, text_width, color, show_title):
    fill = color
    out, num_lists = [], 0
    if title and show_title:
        out.append(_w_p([(title, "")], style="Title"))
    for b in blocks:
        t = b["t"]
        if t == "h":
            out.append(_w_p([(b["text"], "")], style="Heading%d" % b["level"]))
        elif t == "p":
            out.append(_w_p(b["runs"], style=b.get("style"), align=b.get("align"), size=b.get("size"),
                            indent=int(b.get("indent") or 0) * 20, keep=b.get("keep"), color=b.get("color")))
        elif t == "bul":
            for item in b["items"]:
                out.append(_w_p(item, style="ListParagraph", numid=1, ilvl=min(2, b.get("level", 0))))
        elif t == "num":
            num_lists += 1
            for item in b["items"]:
                out.append(_w_p(item, style="ListParagraph", numid=1 + num_lists))
        elif t == "table":
            out.append(_w_table(b, text_width, fill, 9.5))
            out.append(_w_p([("", "")], before=0, after=80))
        elif t == "kv":
            lw = int(b.get("label_width", 1.15) * 1440)
            rows = []
            for k, v in b["pairs"]:
                rows.append("<w:tr><w:tc><w:tcPr><w:tcW w:w=\"%d\" w:type=\"dxa\"/></w:tcPr>%s</w:tc>"
                            "<w:tc><w:tcPr><w:tcW w:w=\"%d\" w:type=\"dxa\"/></w:tcPr>%s</w:tc></w:tr>" %
                            (lw, _w_p([(k, "b")], before=0, after=40), text_width - lw, _w_p(v, before=0, after=40)))
            out.append('<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblLayout w:type="fixed"/></w:tblPr>'
                       '<w:tblGrid><w:gridCol w:w="%d"/><w:gridCol w:w="%d"/></w:tblGrid>%s</w:tbl>' %
                       (text_width, lw, text_width - lw, "".join(rows)))
            out.append(_w_p([("", "")], before=0, after=60))
        elif t == "sig":
            out.append(_docx_sig(b, text_width))
        elif t == "card":
            w = int(text_width * b.get("width", 0.72))
            body = []
            for k, v in b["pairs"]:
                body.append(_w_p([(k + ": ", ""), (v, "b")], before=0, after=30, size=10))
            if b.get("footer"):
                body.append(_w_p([(b["footer"], "i")], before=80, after=0, size=8, color="595959"))
            edge = '<w:%s w:val="single" w:sz="8" w:space="0" w:color="7F7F7F"/>'
            out.append(
                '<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblBorders>%s</w:tblBorders><w:tblLayout w:type="fixed"/>'
                '<w:tblCellMar><w:top w:w="60" w:type="dxa"/><w:left w:w="140" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/>'
                '<w:right w:w="140" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid><w:gridCol w:w="%d"/></w:tblGrid>'
                '<w:tr><w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/><w:shd w:val="clear" w:color="auto" w:fill="%s"/></w:tcPr>%s</w:tc></w:tr>'
                '<w:tr><w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/></w:tcPr>%s</w:tc></w:tr></w:tbl>' %
                (w, "".join(edge % e for e in ("top", "left", "bottom", "right")), w, w, fill,
                 _w_p([(b["title"], "b")], before=40, after=40, color="FFFFFF", size=12), w, "".join(body)))
            out.append(_w_p([("", "")], before=0, after=80))
        elif t == "code":
            for line in b["text"].split("\n"):
                out.append(_w_p([(line, "")], style="Code"))
            out.append(_w_p([("", "")], before=0, after=80))
        elif t == "rule":
            out.append(_w_p([("", "")], border=True, before=0, after=120))
        elif t == "spacer":
            out.append(_w_p([("", "")], before=0, after=int(b.get("pts", 8) * 20)))
        elif t == "pb":
            out.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        elif t == "stamp":
            out.append(_w_p([(b["text"], "b")], align="right", size=16, color=_hex(b.get("color"), "B42318")))
        else:
            raise ValueError("unknown block type %r" % t)
    return "".join(out), num_lists


def _docx_sig(b, text_width):
    parties = b["parties"]
    if b.get("style") == "letter":
        out = []
        for p in parties:
            out.append(_w_p([(p.get("closing", "Sincerely,"), "")], before=240, after=p.get("signed") and 60 or 480,
                            keep=True))
            if p.get("signed"):
                out.append(_w_p([(p["name"], "i")], before=0, after=60, size=15, color="1F2A44", keep=True))
            out.append(_w_p([(p["name"], "b")], before=0, after=0, keep=True))
            if p.get("title"):
                out.append(_w_p([(p["title"], "")], before=0, after=0, keep=True))
            if p.get("org"):
                out.append(_w_p([(p["org"], "")], before=0, after=0))
        return "".join(out)
    cols = 2 if len(parties) > 1 else 1
    width = text_width // 2
    xml = []
    for i in range(0, len(parties), cols):
        cells = []
        for p in parties[i:i + cols]:
            body = []
            if p.get("org"):
                body.append(_w_p([(p["org"], "b")], before=240, after=200, keep=True))
            signed = p.get("signed")
            body.append(_w_p([("By: ", ""), (("/s/ " + p["name"]) if signed else "", "i")], before=0, after=0,
                             border=True, keep=True))
            body.append(_w_p([("Name: " + p.get("name", ""), "")], before=60, after=0, keep=True))
            body.append(_w_p([("Title: " + p.get("title", ""), "")], before=0, after=0, keep=True))
            body.append(_w_p([("Date: " + (p.get("date") or ""), "")], before=0, after=120))
            cells.append("".join(body))
        while len(cells) < cols:
            cells.append(_w_p([("", "")]))
        xml.append(_w_plain_table(cells, [width] * cols if cols == 2 else [width]))
        xml.append(_w_p([("", "")], before=0, after=60))
    return "".join(xml)


def _docx_styles(color, font, heading_font):
    def style(sid, name, ppr="", rpr="", based="Normal", nxt=None, default=False, kind="paragraph", q=True,
              prio=None):
        parts = ['<w:style w:type="%s"%s w:styleId="%s"><w:name w:val="%s"/>' %
                 (kind, ' w:default="1"' if default else "", sid, name)]
        if based and not default:
            parts.append('<w:basedOn w:val="%s"/>' % based)
        if nxt:
            parts.append('<w:next w:val="%s"/>' % nxt)
        if prio is not None:
            parts.append('<w:uiPriority w:val="%d"/>' % prio)
        if q:
            parts.append("<w:qFormat/>")
        if ppr:
            parts.append("<w:pPr>%s</w:pPr>" % ppr)
        if rpr:
            parts.append("<w:rPr>%s</w:rPr>" % rpr)
        parts.append("</w:style>")
        return "".join(parts)

    hf = '<w:rFonts w:ascii="%s" w:hAnsi="%s" w:cs="%s"/>' % (heading_font, heading_font, heading_font)
    styles = [
        style("Normal", "Normal", default=True),
        '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont">'
        '<w:name w:val="Default Paragraph Font"/><w:uiPriority w:val="1"/><w:semiHidden/></w:style>',
        '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/>'
        '<w:uiPriority w:val="99"/><w:semiHidden/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar>'
        '<w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/>'
        '<w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>',
        '<w:style w:type="numbering" w:default="1" w:styleId="NoList"><w:name w:val="No List"/>'
        '<w:uiPriority w:val="99"/><w:semiHidden/></w:style>',
        style("Title", "Title", '<w:spacing w:before="0" w:after="200"/><w:contextualSpacing/>',
              hf + '<w:color w:val="%s"/><w:sz w:val="52"/><w:szCs w:val="52"/>' % color, nxt="Normal", prio=10),
        style("Subtitle", "Subtitle", '<w:spacing w:before="0" w:after="240"/>',
              '<w:color w:val="595959"/><w:sz w:val="26"/><w:szCs w:val="26"/>', nxt="Normal", prio=11),
        style("Heading1", "heading 1", '<w:keepNext/><w:keepLines/><w:spacing w:before="360" w:after="120"/>'
              '<w:outlineLvl w:val="0"/>', hf + '<w:b/><w:color w:val="%s"/><w:sz w:val="32"/><w:szCs w:val="32"/>' % color,
              nxt="Normal", prio=9),
        style("Heading2", "heading 2", '<w:keepNext/><w:keepLines/><w:spacing w:before="240" w:after="80"/>'
              '<w:outlineLvl w:val="1"/>', hf + '<w:b/><w:color w:val="%s"/><w:sz w:val="26"/><w:szCs w:val="26"/>' % color,
              nxt="Normal", prio=9),
        style("Heading3", "heading 3", '<w:keepNext/><w:keepLines/><w:spacing w:before="200" w:after="60"/>'
              '<w:outlineLvl w:val="2"/>', hf + '<w:b/><w:color w:val="404040"/><w:sz w:val="23"/><w:szCs w:val="23"/>',
              nxt="Normal", prio=9),
        style("ListParagraph", "List Paragraph", '<w:spacing w:after="60"/><w:ind w:left="720"/><w:contextualSpacing/>',
              prio=34),
        style("Header", "header", '<w:tabs><w:tab w:val="center" w:pos="4680"/><w:tab w:val="right" w:pos="9360"/>'
              '</w:tabs><w:spacing w:after="0"/>', '<w:color w:val="595959"/><w:sz w:val="18"/><w:szCs w:val="18"/>',
              q=False, prio=99),
        style("Footer", "footer", '<w:tabs><w:tab w:val="center" w:pos="4680"/><w:tab w:val="right" w:pos="9360"/>'
              '</w:tabs><w:spacing w:after="0"/>', '<w:color w:val="595959"/><w:sz w:val="16"/><w:szCs w:val="16"/>',
              q=False, prio=99),
        style("Code", "Code", '<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/><w:spacing w:before="0" w:after="0" '
              'w:line="240" w:lineRule="auto"/>', '<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/>'
              '<w:sz w:val="18"/><w:szCs w:val="18"/>', q=True, prio=20),
        '<w:style w:type="table" w:styleId="TableGrid"><w:name w:val="Table Grid"/><w:basedOn w:val="TableNormal"/>'
        '<w:uiPriority w:val="39"/><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr><w:tblPr>'
        '<w:tblBorders><w:top w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="auto"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="auto"/></w:tblBorders></w:tblPr></w:style>',
    ]
    defaults = ('<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="%s" w:hAnsi="%s" w:eastAsia="%s" w:cs="%s"/>'
                '<w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/>'
                '</w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="140" w:line="264" w:lineRule="auto"/>'
                "</w:pPr></w:pPrDefault></w:docDefaults>") % (font, font, font, font)
    return '%s<w:styles xmlns:w="%s">%s%s</w:styles>' % (_XML, _W, defaults, "".join(styles))


def _docx_numbering(num_lists):
    def lvl(i, fmt, text, font=None, left=None):
        left = left or 720 * (i + 1)
        rpr = '<w:rPr><w:rFonts w:ascii="%s" w:hAnsi="%s" w:hint="default"/></w:rPr>' % (font, font) if font else ""
        return ('<w:lvl w:ilvl="%d"><w:start w:val="1"/><w:numFmt w:val="%s"/><w:lvlText w:val="%s"/>'
                '<w:lvlJc w:val="left"/><w:pPr><w:ind w:left="%d" w:hanging="360"/></w:pPr>%s</w:lvl>' %
                (i, fmt, text, left, rpr))
    bullets = "".join([lvl(0, "bullet", "\u2022", "Symbol"), lvl(1, "bullet", "o", "Courier New"),
                       lvl(2, "bullet", "\u2022", "Symbol")])
    decimal = "".join([lvl(0, "decimal", "%1."), lvl(1, "lowerLetter", "%2."), lvl(2, "lowerRoman", "%3.")])
    # One abstract definition per numbered list: every renderer then restarts each list at 1.
    out = [_XML, '<w:numbering xmlns:w="%s">' % _W,
           '<w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>%s</w:abstractNum>' % bullets]
    for i in range(max(1, num_lists)):
        out.append('<w:abstractNum w:abstractNumId="%d"><w:multiLevelType w:val="hybridMultilevel"/>%s</w:abstractNum>' %
                   (i + 1, decimal))
    out.append('<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>')
    for i in range(num_lists):
        out.append('<w:num w:numId="%d"><w:abstractNumId w:val="%d"/></w:num>' % (i + 2, i + 1))
    out.append("</w:numbering>")
    return "".join(out)


def _field(code):
    return ('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> %s </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r>' % code)


def _core_props(title, author, created, modified, last_by=None, subject=None, keywords=None, revision=None):
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    return ('%s<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            "<dc:title>%s</dc:title>%s<dc:creator>%s</dc:creator>%s<cp:lastModifiedBy>%s</cp:lastModifiedBy>%s"
            '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created>'
            '<dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified></cp:coreProperties>' %
            (_XML, _x(title or ""), "<dc:subject>%s</dc:subject>" % _x(subject) if subject else "", _x(author or ""),
             "<cp:keywords>%s</cp:keywords>" % _x(keywords) if keywords else "", _x(last_by or author or ""),
             "<cp:revision>%d</cp:revision>" % revision if revision else "",
             created.strftime(stamp), modified.strftime(stamp)))


def _app_props(application, company, version="16.0000", extra=""):
    return ('%s<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
            'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
            "<Application>%s</Application>%s<Company>%s</Company><AppVersion>%s</AppVersion></Properties>" %
            (_XML, _x(application), extra, _x(company or ""), version))


def docx_bytes(title, blocks, *, author, company, created, header_text=None, footer_text=None, color=None,
               modified=None, last_modified_by=None, subject=None, keywords=None, show_title=True, landscape=False,
               font="Calibri", heading_font=None, revision=None):
    created = _as_dt(created)
    modified = _as_dt(modified) if modified else created
    color = _hex(color)
    heading_font = heading_font or font
    page_w, page_h = (15840, 12240) if landscape else (12240, 15840)
    margin = 1440 if not landscape else 1080
    text_width = page_w - 2 * margin
    body, num_lists = _docx_body(title, blocks, text_width, color, show_title)
    ns = 'xmlns:w="%s" xmlns:r="%s"' % (_W, _R)
    sect = ('<w:sectPr><w:headerReference w:type="default" r:id="rId4"/><w:footerReference w:type="default" r:id="rId5"/>'
            '<w:pgSz w:w="%d" w:h="%d"%s/><w:pgMar w:top="%d" w:right="%d" w:bottom="%d" w:left="%d" w:header="708" '
            'w:footer="708" w:gutter="0"/><w:cols w:space="708"/><w:docGrid w:linePitch="360"/></w:sectPr>' %
            (page_w, page_h, ' w:orient="landscape"' if landscape else "", margin, margin, margin, margin))
    document = "%s<w:document %s><w:body>%s%s</w:body></w:document>" % (_XML, ns, body, sect)
    right_tab = text_width
    tabs = '<w:tabs><w:tab w:val="right" w:pos="%d"/></w:tabs>' % right_tab
    header = ('%s<w:hdr %s><w:p><w:pPr><w:pStyle w:val="Header"/>%s</w:pPr>%s</w:p></w:hdr>' %
              (_XML, ns, tabs, _w_run(header_text) if header_text else ""))
    footer = ('%s<w:ftr %s><w:p><w:pPr><w:pStyle w:val="Footer"/>%s</w:pPr>%s<w:r><w:tab/>'
              '<w:t xml:space="preserve">Page </w:t></w:r>%s<w:r><w:t xml:space="preserve"> of </w:t></w:r>%s</w:p></w:ftr>' %
              (_XML, ns, tabs, _w_run(footer_text) if footer_text else "", _field("PAGE"), _field("NUMPAGES")))
    settings = ('%s<w:settings xmlns:w="%s"><w:zoom w:percent="100"/><w:defaultTabStop w:val="720"/>'
                '<w:characterSpacingControl w:val="doNotCompress"/><w:compat><w:compatSetting w:name="compatibilityMode" '
                'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>' % (_XML, _W))
    content_types = (
        '%s<Types xmlns="%s"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="%sdocument.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="%sstyles+xml"/>'
        '<Override PartName="/word/numbering.xml" ContentType="%snumbering+xml"/>'
        '<Override PartName="/word/settings.xml" ContentType="%ssettings+xml"/>'
        '<Override PartName="/word/header1.xml" ContentType="%sheader+xml"/>'
        '<Override PartName="/word/footer1.xml" ContentType="%sfooter+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        "</Types>" % (_XML, _CT, _WML, _WML, _WML, _WML, _WML, _WML))
    root_rels = ('%s<Relationships xmlns="%s"><Relationship Id="rId1" Type="%sofficeDocument" Target="word/document.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
                 'Target="docProps/core.xml"/><Relationship Id="rId3" Type="%sextended-properties" Target="docProps/app.xml"/>'
                 "</Relationships>" % (_XML, _PKG_REL, _ODR, _ODR))
    doc_rels = ('%s<Relationships xmlns="%s"><Relationship Id="rId1" Type="%sstyles" Target="styles.xml"/>'
                '<Relationship Id="rId2" Type="%snumbering" Target="numbering.xml"/>'
                '<Relationship Id="rId3" Type="%ssettings" Target="settings.xml"/>'
                '<Relationship Id="rId4" Type="%sheader" Target="header1.xml"/>'
                '<Relationship Id="rId5" Type="%sfooter" Target="footer1.xml"/></Relationships>' %
                (_XML, _PKG_REL, _ODR, _ODR, _ODR, _ODR, _ODR))
    parts = [
        ("[Content_Types].xml", content_types),
        ("_rels/.rels", root_rels),
        ("word/document.xml", document),
        ("word/_rels/document.xml.rels", doc_rels),
        ("word/styles.xml", _docx_styles(color, font, heading_font)),
        ("word/numbering.xml", _docx_numbering(num_lists)),
        ("word/settings.xml", settings),
        ("word/header1.xml", header),
        ("word/footer1.xml", footer),
        ("docProps/core.xml", _core_props(title, author, created, modified, last_modified_by, subject, keywords,
                                          revision or 2)),
        ("docProps/app.xml", _app_props("Microsoft Office Word", company)),
    ]
    return zip_bytes([(n, d.encode("utf-8")) for n, d in parts], modified)


def write_docx(path, title, blocks, *, author, company, created, header_text=None, footer_text=None, **kw):
    """Write a Word document. Extra keyword arguments: color (hex heading colour), modified, last_modified_by,
    subject, keywords, show_title, landscape, font, heading_font, revision."""
    return _write(path, docx_bytes(title, blocks, author=author, company=company, created=created,
                                   header_text=header_text, footer_text=footer_text, **kw))


# ============================================================================ XLSX
class Cell(object):
    """A typed cell. fmt: money, money0, int, float, pct, pct0, date, datetime, text, num1, num3 or None."""
    __slots__ = ("value", "fmt", "bold", "formula", "fill")

    def __init__(self, value, fmt=None, bold=False, formula=None, fill=None):
        self.value, self.fmt, self.bold, self.formula, self.fill = value, fmt, bold, formula, fill


def Money(value, bold=False):
    return Cell(value, "money", bold)


def Pct(value, bold=False):
    return Cell(value, "pct", bold)


def Bold(value, fmt=None):
    return Cell(value, fmt, True)


def Formula(expr, value, fmt=None, bold=False):
    """A formula with its cached result (viewers that do not recalculate show the cached value)."""
    return Cell(value, fmt, bold, formula=expr.lstrip("="))


def col_letter(index):
    """0 -> A, 25 -> Z, 26 -> AA."""
    s, n = "", index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        s = chr(65 + rem) + s
    return s


_NUMFMT = {None: 0, "general": 0, "int": 3, "float": 4, "pct0": 9, "text": 49, "num2": 2,
           "date": 164, "money": 165, "money0": 166, "pct": 167, "datetime": 168, "num1": 169, "num3": 170}
_CUSTOM_NUMFMT = [(164, "mm/dd/yyyy"), (165, '"$"#,##0.00'), (166, '"$"#,##0'), (167, "0.0%"),
                  (168, "mm/dd/yyyy hh:mm"), (169, "0.0"), (170, "0.000")]
_EPOCH = dt.date(1899, 12, 30)


def _serial(v):
    if isinstance(v, dt.datetime):
        delta = v - dt.datetime(1899, 12, 30)
        return delta.days + delta.seconds / 86400.0
    return (v - _EPOCH).days


def _sheet_name(name, used):
    clean = re.sub(r"[\[\]:*?/\\]", " ", str(name)).strip().strip("'")[:31] or "Sheet"
    base, n = clean, 1
    while clean.lower() in used:
        n += 1
        suffix = " (%d)" % n
        clean = base[:31 - len(suffix)] + suffix
    used.add(clean.lower())
    return clean


def _display_len(v, fmt):
    if v is None:
        return 0
    if isinstance(v, bool):
        return 5
    if isinstance(v, (dt.date, dt.datetime)):
        return 16 if isinstance(v, dt.datetime) else 10
    if isinstance(v, float) or isinstance(v, int):
        if fmt in ("money", "float"):
            return len("{:,.2f}".format(v)) + (2 if fmt == "money" else 0)
        if fmt in ("pct", "pct0"):
            return 7
        return len("{:,}".format(v)) if isinstance(v, int) else len("%.2f" % v)
    return max(len(line) for line in str(v).split("\n"))


def xlsx_bytes(sheets, *, author, created, company=None, title=None, modified=None, last_modified_by=None,
               color=None):
    """Build a workbook. Each sheet is a dict:

        name      sheet tab name
        columns   header labels (or None for a free-form sheet with no header row)
        rows      list of rows; a cell is None, str, int, float, bool, date, datetime or Cell
        formats   optional per-column default format names for raw values
        widths    optional column widths in characters (auto-sized when omitted)
        preamble  optional rows written above the header (report title, "as of" line)
        freeze / autofilter   default True when ``columns`` is given
    """
    created = _as_dt(created)
    modified = _as_dt(modified) if modified else created
    header_fill = _hex(color)
    strings, string_index = [], {}
    xfs, xf_index = [], {}

    def xf(fmt=None, bold=False, kind=""):
        key = (fmt if fmt in _NUMFMT else None, bool(bold), kind)
        if key not in xf_index:
            xf_index[key] = len(xfs)
            xfs.append(key)
        return xf_index[key]

    xf()  # index 0: default

    def sst(text):
        text = _ILLEGAL_XML.sub("", str(text))
        if text not in string_index:
            string_index[text] = len(strings)
            strings.append(text)
        return string_index[text]

    def cell_xml(ref, value, col_fmt, kind=""):
        fmt, bold, formula = col_fmt, kind in ("header", "title"), None
        if isinstance(value, Cell):
            fmt = value.fmt if value.fmt is not None else col_fmt
            bold = bold or value.bold
            formula = value.formula
            kind = value.fill or kind
            value = value.value
        if value is None and formula is None:
            if kind or bold:
                return '<c r="%s" s="%d"/>' % (ref, xf(fmt, bold, kind))
            return ""
        f_xml = "<f>%s</f>" % _x(formula) if formula else ""
        if isinstance(value, bool):
            return '<c r="%s" s="%d" t="b">%s<v>%d</v></c>' % (ref, xf(None, bold, kind), f_xml, int(value))
        if isinstance(value, (dt.date, dt.datetime)):
            if fmt not in ("date", "datetime"):
                fmt = "datetime" if isinstance(value, dt.datetime) else "date"
            return '<c r="%s" s="%d">%s<v>%s</v></c>' % (ref, xf(fmt, bold, kind), f_xml, repr(_serial(value)))
        if isinstance(value, (int, float)):
            if fmt == "text":
                fmt = None
            if isinstance(value, float):
                value = round(value, 6)
                text = repr(value)
            else:
                text = str(value)
            return '<c r="%s" s="%d">%s<v>%s</v></c>' % (ref, xf(fmt, bold, kind), f_xml, text)
        if value is None:
            return '<c r="%s" s="%d">%s</c>' % (ref, xf(fmt, bold, kind), f_xml)
        style = xf("text" if fmt == "text" else None, bold, kind)
        return '<c r="%s" s="%d" t="s"><v>%d</v></c>' % (ref, style, sst(value))

    used_names, sheet_xml, sheet_names, defined = set(), [], [], []
    for si, sh in enumerate(sheets):
        name = _sheet_name(sh.get("name") or "Sheet%d" % (si + 1), used_names)
        sheet_names.append(name)
        columns = sh.get("columns")
        rows = sh.get("rows") or []
        preamble = sh.get("preamble") or []
        formats = list(sh.get("formats") or [])
        ncols = max([len(columns or [])] + [len(r) for r in rows] + [len(r) for r in preamble] + [1])
        formats += [None] * (ncols - len(formats))
        xml_rows, r = [], 0
        lens = [0] * ncols
        for pr in preamble:
            r += 1
            cells = "".join(cell_xml("%s%d" % (col_letter(c), r), v, None, "title" if r == 1 else "")
                            for c, v in enumerate(pr))
            xml_rows.append('<row r="%d">%s</row>' % (r, cells))
        header_row = None
        if columns:
            r += 1
            header_row = r
            cells = "".join(cell_xml("%s%d" % (col_letter(c), r), v, None, "header") for c, v in enumerate(columns))
            xml_rows.append('<row r="%d" ht="18" customHeight="1">%s</row>' % (r, cells))
            for c, v in enumerate(columns):
                lens[c] = max(lens[c], len(str(v)) + 3)
        for row in rows:
            r += 1
            cells = []
            for c, v in enumerate(row):
                cells.append(cell_xml("%s%d" % (col_letter(c), r), v, formats[c]))
                raw, fmt = (v.value, v.fmt or formats[c]) if isinstance(v, Cell) else (v, formats[c])
                lens[c] = max(lens[c], _display_len(raw, fmt))
            xml_rows.append('<row r="%d">%s</row>' % (r, "".join(cells)))
        last_row = max(r, 1)
        widths = sh.get("widths") or [max(8, min(60, n + 2)) for n in lens]
        widths = list(widths) + [10] * (ncols - len(widths))
        ref = "A1:%s%d" % (col_letter(ncols - 1), last_row)
        freeze = sh.get("freeze", bool(columns)) and header_row
        views = '<sheetView workbookViewId="0"%s>' % (' tabSelected="1"' if si == 0 else "")
        if freeze:
            views += ('<pane ySplit="%d" topLeftCell="A%d" activePane="bottomLeft" state="frozen"/>'
                      '<selection pane="bottomLeft" activeCell="A%d" sqref="A%d"/>' %
                      (header_row, header_row + 1, header_row + 1, header_row + 1))
        views += "</sheetView>"
        cols = "".join('<col min="%d" max="%d" width="%s" customWidth="1"/>' % (i + 1, i + 1, ("%.2f" % w).rstrip("0").rstrip("."))
                       for i, w in enumerate(widths[:ncols]))
        auto = ""
        if sh.get("autofilter", bool(columns)) and header_row and last_row > header_row:
            aref = "A%d:%s%d" % (header_row, col_letter(len(columns) - 1), last_row)
            auto = '<autoFilter ref="%s"/>' % aref
            defined.append('<definedName name="_xlnm._FilterDatabase" localSheetId="%d" hidden="1">\'%s\'!$A$%d:$%s$%d'
                           "</definedName>" % (si, _x(name.replace("'", "''")), header_row,
                                               col_letter(len(columns) - 1), last_row))
        sheet_xml.append(
            '%s<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="%s">'
            '<dimension ref="%s"/><sheetViews>%s</sheetViews><sheetFormatPr defaultRowHeight="15"/><cols>%s</cols>'
            "<sheetData>%s</sheetData>%s"
            '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
            '<pageSetup orientation="landscape"/></worksheet>' %
            (_XML, _R, ref, views, cols, "".join(xml_rows), auto))

    # styles
    fonts = ('<fonts count="3"><font><sz val="11"/><color rgb="FF000000"/><name val="Calibri"/><family val="2"/></font>'
             '<font><b/><sz val="11"/><color rgb="FF000000"/><name val="Calibri"/><family val="2"/></font>'
             '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/><family val="2"/></font></fonts>')
    fills = ('<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
             '<fill><patternFill patternType="solid"><fgColor rgb="FF%s"/><bgColor indexed="64"/></patternFill></fill>'
             '<fill><patternFill patternType="solid"><fgColor rgb="FFF2F2F2"/><bgColor indexed="64"/></patternFill></fill>'
             '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF2CC"/><bgColor indexed="64"/></patternFill></fill>'
             "</fills>" % header_fill)
    borders = ('<borders count="3"><border><left/><right/><top/><bottom/><diagonal/></border>'
               '<border><left style="thin"><color rgb="FF7F7F7F"/></left><right style="thin"><color rgb="FF7F7F7F"/></right>'
               '<top style="thin"><color rgb="FF7F7F7F"/></top><bottom style="thin"><color rgb="FF7F7F7F"/></bottom><diagonal/></border>'
               '<border><left/><right/><top style="thin"><color rgb="FF000000"/></top>'
               '<bottom style="double"><color rgb="FF000000"/></bottom><diagonal/></border></borders>')
    xf_xml = []
    for fmt, bold, kind in xfs:
        font = 2 if kind == "header" else 1 if (bold or kind in ("title", "total")) else 0
        fill = {"header": 2, "total": 3, "note": 4}.get(kind, 0)
        border = {"header": 1, "total": 2}.get(kind, 0)
        num = _NUMFMT.get(fmt, 0)
        attrs = 'numFmtId="%d" fontId="%d" fillId="%d" borderId="%d" xfId="0"' % (num, font, fill, border)
        if num:
            attrs += ' applyNumberFormat="1"'
        if font:
            attrs += ' applyFont="1"'
        if fill:
            attrs += ' applyFill="1"'
        if border:
            attrs += ' applyBorder="1"'
        if kind == "header":
            xf_xml.append('<xf %s applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>' % attrs)
        else:
            xf_xml.append("<xf %s/>" % attrs)
    styles = ('%s<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="%d">%s</numFmts>'
              '%s%s%s<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="%d">%s</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/>'
              '</cellStyles><dxfs count="0"/><tableStyles count="0" defaultTableStyle="TableStyleMedium2" '
              'defaultPivotStyle="PivotStyleLight16"/></styleSheet>' %
              (_XML, len(_CUSTOM_NUMFMT),
               "".join('<numFmt numFmtId="%d" formatCode="%s"/>' % (i, _xa(c)) for i, c in _CUSTOM_NUMFMT),
               fonts, fills, borders, len(xf_xml), "".join(xf_xml)))
    total_refs = sum(x.count(' t="s"') for x in sheet_xml)
    sst_xml = ('%s<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="%d" uniqueCount="%d">%s</sst>' %
               (_XML, total_refs, len(strings),
                "".join('<si><t xml:space="preserve">%s</t></si>' % _x(s) for s in strings)))
    workbook = ('%s<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="%s"><workbookPr/>'
                '<bookViews><workbookView xWindow="0" yWindow="0" windowWidth="28800" windowHeight="17600"/></bookViews>'
                "<sheets>%s</sheets>%s<calcPr calcId=\"191029\" fullCalcOnLoad=\"1\"/></workbook>" %
                (_XML, _R, "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (_xa(n), i + 1, i + 1)
                                   for i, n in enumerate(sheet_names)),
                 "<definedNames>%s</definedNames>" % "".join(defined) if defined else ""))
    n = len(sheet_names)
    wb_rels = ('%s<Relationships xmlns="%s">%s<Relationship Id="rId%d" Type="%sstyles" Target="styles.xml"/>'
               '<Relationship Id="rId%d" Type="%ssharedStrings" Target="sharedStrings.xml"/></Relationships>' %
               (_XML, _PKG_REL, "".join('<Relationship Id="rId%d" Type="%sworksheet" Target="worksheets/sheet%d.xml"/>' %
                                        (i + 1, _ODR, i + 1) for i in range(n)), n + 1, _ODR, n + 2, _ODR))
    content_types = (
        '%s<Types xmlns="%s"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="%ssheet.main+xml"/>%s'
        '<Override PartName="/xl/styles.xml" ContentType="%sstyles+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" ContentType="%ssharedStrings+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        "</Types>" % (_XML, _CT, _SML,
                      "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="%sworksheet+xml"/>' % (i + 1, _SML)
                              for i in range(n)), _SML, _SML))
    root_rels = ('%s<Relationships xmlns="%s"><Relationship Id="rId1" Type="%sofficeDocument" Target="xl/workbook.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
                 'Target="docProps/core.xml"/><Relationship Id="rId3" Type="%sextended-properties" Target="docProps/app.xml"/>'
                 "</Relationships>" % (_XML, _PKG_REL, _ODR, _ODR))
    parts = [("[Content_Types].xml", content_types), ("_rels/.rels", root_rels), ("xl/workbook.xml", workbook),
             ("xl/_rels/workbook.xml.rels", wb_rels)]
    parts += [("xl/worksheets/sheet%d.xml" % (i + 1), x) for i, x in enumerate(sheet_xml)]
    parts += [("xl/styles.xml", styles), ("xl/sharedStrings.xml", sst_xml),
              ("docProps/core.xml", _core_props(title or "", author, created, modified, last_modified_by)),
              ("docProps/app.xml", _app_props("Microsoft Excel", company))]
    return zip_bytes([(nm, d.encode("utf-8")) for nm, d in parts], modified)


def write_xlsx(path, sheets, *, author, created, **kw):
    """Write a workbook. Extra keyword arguments: company, title, modified, last_modified_by, color."""
    return _write(path, xlsx_bytes(sheets, author=author, created=created, **kw))


# ============================================================================ PDF
_HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
         556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667,
         556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
         556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722,
         500, 500, 500, 334, 260, 334, 584]
_HELV_B = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
           556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556,
           722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333,
           556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556,
           778, 556, 556, 500, 389, 280, 389, 584]
_HIGH = {0x95: 350, 0x96: 556, 0x91: 222, 0x92: 222, 0x93: 333, 0x94: 333, 0xA0: 278, 0xB0: 400, 0xA7: 556,
         0xAE: 737, 0xA9: 737}
_PDF_FONTS = [("F1", "Helvetica"), ("F2", "Helvetica-Bold"), ("F3", "Helvetica-Oblique"),
              ("F4", "Helvetica-BoldOblique"), ("F5", "Courier"), ("F6", "Courier-Bold")]
_PDF_SUBST = {"\u2192": "->", "\u2190": "<-", "\u2713": "x", "\u2714": "x", "\u2010": "-", "\u2011": "-",
              "\u2212": "-", "\u00a0": " ", "\u2009": " ", "\u202f": " ", "\u2264": "<=", "\u2265": ">="}


def _font_for(fmt):
    if "c" in fmt:
        return "F6" if "b" in fmt else "F5"
    if "b" in fmt and "i" in fmt:
        return "F4"
    if "b" in fmt:
        return "F2"
    if "i" in fmt:
        return "F3"
    return "F1"


def _enc(text):
    text = str(text)
    for k, v in _PDF_SUBST.items():
        if k in text:
            text = text.replace(k, v)
    return text.encode("cp1252", "replace")


def _sw(text, font, size):
    """Width of ``text`` in points for one of the built-in fonts."""
    data = _enc(text)
    if font in ("F5", "F6"):
        return 0.6 * size * len(data)
    table = _HELV_B if font in ("F2", "F4") else _HELV
    total = 0
    for byte in data:
        if 32 <= byte <= 126:
            total += table[byte - 32]
        else:
            total += _HIGH.get(byte, 556)
    return total * size / 1000.0


def _lit(text):
    out = []
    for byte in _enc(text):
        if byte in (0x28, 0x29, 0x5C):
            out.append("\\" + chr(byte))
        elif 32 <= byte <= 126:
            out.append(chr(byte))
        else:
            out.append("\\%03o" % byte)
    return "(" + "".join(out) + ")"


def _info_str(text):
    text = str(text)
    if all(32 <= ord(c) < 127 for c in text):
        return "(" + text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"
    return "<FEFF" + text.encode("utf-16-be").hex().upper() + ">"


def _rgb(hexcolor):
    c = _hex(hexcolor)
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _col(rgb):
    return "%.3f %.3f %.3f" % rgb


def _wrap(runs, width, size):
    """Greedy word wrap of formatted runs. Returns lines; a line is a list of (text, font) segments."""
    tokens = []
    for text, fmt in runs:
        font = _font_for(fmt)
        for para_i, para in enumerate(str(text).replace("\t", "    ").split("\n")):
            if para_i:
                tokens.append(("\n", font))
            for word in re.findall(r"\S+|\s+", para):
                tokens.append((word, font))
    lines, cur, cur_w = [], [], 0.0

    def push():
        while cur and cur[-1][0].isspace():
            cur.pop()
        merged = []
        for word, font in cur:
            if merged and merged[-1][1] == font:
                merged[-1] = (merged[-1][0] + word, font)
            else:
                merged.append((word, font))
        lines.append(merged)

    for word, font in tokens:
        if word == "\n":
            push()
            cur, cur_w = [], 0.0
            continue
        w = _sw(word, font, size)
        if word.isspace():
            if cur:
                cur.append((" ", font))
                cur_w += _sw(" ", font, size)
            continue
        if cur and cur_w + w > width:
            push()
            cur, cur_w = [], 0.0
        while w > width and len(word) > 1:  # a single token wider than the line: hard split
            cut = len(word)
            while cut > 1 and _sw(word[:cut], font, size) > width:
                cut -= 1
            cur.append((word[:cut], font))
            push()
            cur, cur_w = [], 0.0
            word = word[cut:]
            w = _sw(word, font, size)
        cur.append((word, font))
        cur_w += w
    push()
    return lines or [[]]


class _PdfLayout(object):
    def __init__(self, size, color, letterhead, header_text, footer_text, base, page_numbers):
        self.W, self.H = size
        self.L, self.R, self.Bm = 60.0, self.W - 60.0, 60.0
        self.color = _rgb(color)
        self.letterhead, self.header_text, self.footer_text = letterhead, header_text, footer_text
        self.base = base
        self.page_numbers = page_numbers
        self.pages = []
        self.ops = None
        self.y = 0.0
        self._new_page()

    # ---- primitives
    def _text(self, x, y, text, font="F1", size=10.0, color=(0, 0, 0)):
        if text == "":
            return
        self.ops.append("BT %s rg /%s %.2f Tf 1 0 0 1 %.2f %.2f Tm %s Tj ET" % (_col(color), font, size, x, y, _lit(text)))

    def _segments(self, x, y, segs, size, color=(0, 0, 0)):
        for text, font in segs:
            self._text(x, y, text, font, size, color)
            x += _sw(text, font, size)

    def _line(self, x1, y1, x2, y2, width=0.5, color=(0.55, 0.55, 0.55)):
        self.ops.append("%s RG %.2f w %.2f %.2f m %.2f %.2f l S" % (_col(color), width, x1, y1, x2, y2))

    def _rect(self, x, y, w, h, fill=None, stroke=None, width=0.5):
        if fill is not None:
            self.ops.append("%s rg %.2f %.2f %.2f %.2f re f" % (_col(fill), x, y, w, h))
        if stroke is not None:
            self.ops.append("%s RG %.2f w %.2f %.2f %.2f %.2f re S" % (_col(stroke), width, x, y, w, h))

    def _new_page(self):
        self.ops = []
        self.pages.append(self.ops)
        lh = self.letterhead
        if len(self.pages) == 1 and lh:
            lines = lh.get("lines") or []
            if lh.get("style") == "plain":
                self._text(self.L, self.H - 58, lh["name"], "F2", 17, self.color)
                if lh.get("tagline"):
                    self._text(self.L, self.H - 71, lh["tagline"], "F3", 8.5, (0.35, 0.35, 0.35))
                yy = self.H - 46
                for line in lines:
                    self._text(self.R - _sw(line, "F1", 8), yy, line, "F1", 8, (0.3, 0.3, 0.3))
                    yy -= 10.5
                bottom = min(self.H - 80, yy - 2)
                self._line(self.L, bottom, self.R, bottom, 1.2, self.color)
                self.y = bottom - 26
            else:
                band = max(66, 30 + 10.5 * len(lines))
                self._rect(0, self.H - band, self.W, band, fill=self.color)
                self._text(self.L, self.H - 40, lh["name"], "F2", 18, (1, 1, 1))
                if lh.get("tagline"):
                    self._text(self.L, self.H - 54, lh["tagline"], "F3", 8.5, (1, 1, 1))
                yy = self.H - 26
                for line in lines:
                    self._text(self.R - _sw(line, "F1", 8), yy, line, "F1", 8, (1, 1, 1))
                    yy -= 10.5
                self.y = self.H - band - 30
        else:
            if self.header_text:
                self._text(self.L, self.H - 40, self.header_text, "F1", 8, (0.4, 0.4, 0.4))
                self._line(self.L, self.H - 46, self.R, self.H - 46, 0.5)
            self.y = self.H - 68

    def _need(self, height):
        if self.y - height < self.Bm:
            self._new_page()
            return True
        return False

    # ---- blocks
    def para(self, runs, size=None, align=None, indent=0.0, color=(0, 0, 0), after=6.0, lead=None, right_pad=0.0):
        size = size or self.base
        lead = lead or size * 1.36
        width = self.R - self.L - indent - right_pad
        for segs in _wrap(runs, width, size):
            self._need(lead)
            w = sum(_sw(t, f, size) for t, f in segs)
            x = self.L + indent
            if align == "center":
                x = self.L + indent + (width - w) / 2
            elif align == "right":
                x = self.R - right_pad - w
            self._segments(x, self.y - size * 0.8, segs, size, color)
            self.y -= lead
        self.y -= after

    def heading(self, text, level):
        size = {1: 14.0, 2: 11.5, 3: 10.5}[level]
        before = {1: 10.0, 2: 8.0, 3: 5.0}[level]
        self._need(size + before + 30)
        self.y -= before
        color = self.color if level < 3 else (0.2, 0.2, 0.2)
        for segs in _wrap([(text, "b")], self.R - self.L, size):
            self._segments(self.L, self.y - size * 0.8, segs, size, color)
            self.y -= size * 1.3
        if level == 1:
            self._line(self.L, self.y + 1, self.R, self.y + 1, 0.6, self.color)
        self.y -= 5

    def listing(self, items, numbered, level=0):
        size, lead = self.base, self.base * 1.36
        indent = 14.0 + 16.0 * level
        for n, item in enumerate(items, 1):
            label = "%d." % n if numbered else "\u2022"
            first = True
            for segs in _wrap(item, self.R - self.L - indent - 14, size):
                self._need(lead)
                if first:
                    self._text(self.L + indent, self.y - size * 0.8, label, "F1", size)
                    first = False
                self._segments(self.L + indent + 14, self.y - size * 0.8, segs, size)
                self.y -= lead
            self.y -= 2
        self.y -= 5

    def table(self, b):
        header, rows = b.get("header"), b["rows"]
        ncols = max([len(header or [])] + [len(r) for r in rows] + [1])
        rel = b.get("widths") or _auto_widths(header, rows, ncols)
        rel = list(rel) + [rel[-1]] * (ncols - len(rel))
        total = float(sum(rel[:ncols]))
        full = self.R - self.L
        widths = [full * w / total for w in rel[:ncols]]
        size = b.get("size") or 8.5
        lead, pad = size * 1.3, 3.5
        borders = b.get("borders", True)
        head_fill = self.color

        def draw(cells, is_header=False, bold=False, allow_break=True):
            font = "b" if (is_header or bold) else ""
            wrapped = []
            for c in range(ncols):
                val = cells[c] if c < len(cells) else ""
                runs = _runs("" if val is None else val)
                if font:
                    runs = [(t, f + font) for t, f in runs]
                wrapped.append(_wrap(runs, widths[c] - 2 * pad, size))
            height = max(len(w) for w in wrapped) * lead + 2 * pad
            if allow_break and self.y - height < self.Bm:
                self._new_page()
                if header and not is_header:
                    draw(header, is_header=True, allow_break=False)
            top = self.y
            if is_header:
                self._rect(self.L, top - height, full, height, fill=head_fill)
            x = self.L
            for c in range(ncols):
                plain = "".join(t for line in wrapped[c] for t, _ in line).strip()
                right = (not is_header) and bool(_NUMERIC.match(plain or "x"))
                yy = top - pad - size * 0.8
                for segs in wrapped[c]:
                    w = sum(_sw(t, f, size) for t, f in segs)
                    xx = x + widths[c] - pad - w if right else x + pad
                    self._segments(xx, yy, segs, size, (1, 1, 1) if is_header else (0, 0, 0))
                    yy -= lead
                if borders:
                    self._rect(x, top - height, widths[c], height, stroke=(0.62, 0.62, 0.62), width=0.4)
                x += widths[c]
            self.y = top - height

        self._need(40)
        if header:
            draw(header, is_header=True)
        for i, r in enumerate(rows):
            draw(r, bold=b.get("bold_last") and i == len(rows) - 1)
        self.y -= 10

    def kv(self, pairs, label_width):
        size, lead = self.base, self.base * 1.36
        lw = label_width * 72.0
        for k, v in pairs:
            lines = _wrap(v, self.R - self.L - lw, size)
            self._need(lead * len(lines))
            self._text(self.L, self.y - size * 0.8, k, "F2", size)
            for segs in lines:
                self._segments(self.L + lw, self.y - size * 0.8, segs, size)
                self.y -= lead
            self.y -= 1.5
        self.y -= 6

    def sig(self, b):
        size = self.base
        parties = b["parties"]
        if b.get("style") == "letter":
            for p in parties:
                self._need(90)
                self.y -= 6
                self._text(self.L, self.y - size * 0.8, p.get("closing", "Sincerely,"), "F1", size)
                self.y -= 16
                if p.get("signed"):
                    self._text(self.L, self.y - 16, p["name"], "F3", 15, (0.1, 0.15, 0.35))
                self.y -= 30
                self._text(self.L, self.y - size * 0.8, p["name"], "F2", size)
                self.y -= size * 1.36
                for extra in (p.get("title"), p.get("org")):
                    if extra:
                        self._text(self.L, self.y - size * 0.8, extra, "F1", size)
                        self.y -= size * 1.36
                self.y -= 6
            return
        col_w = (self.R - self.L) / 2.0
        for i in range(0, len(parties), 2):
            self._need(112)
            top = self.y - 8
            for j, p in enumerate(parties[i:i + 2]):
                x = self.L + j * col_w
                y = top
                if p.get("org"):
                    for segs in _wrap([(p["org"], "b")], col_w - 20, size):
                        self._segments(x, y - size * 0.8, segs, size)
                        y -= size * 1.3
                y -= 26
                self._text(x, y, "By:", "F1", size)
                if p.get("signed"):
                    self._text(x + 24, y + 2, "/s/ " + p["name"], "F3", 12, (0.1, 0.15, 0.35))
                self._line(x + 20, y - 2, x + col_w - 24, y - 2, 0.6, (0.2, 0.2, 0.2))
                for label, key in (("Name: ", "name"), ("Title: ", "title"), ("Date: ", "date")):
                    y -= size * 1.45
                    self._text(x, y, label + (p.get(key) or ""), "F1", size)
            self.y = top - 112

    def card(self, b):
        width = (self.R - self.L) * b.get("width", 0.72)
        pairs = b["pairs"]
        rows = (len(pairs) + 1) // 2
        foot = 16 if b.get("footer") else 4
        height = 26 + rows * 30 + foot + 6
        self._need(height + 10)
        top = self.y
        self._rect(self.L, top - height, width, height, fill=(0.985, 0.985, 0.985), stroke=(0.35, 0.35, 0.35), width=0.9)
        self._rect(self.L, top - 24, width, 24, fill=self.color)
        self._text(self.L + 10, top - 16.5, b["title"], "F2", 11.5, (1, 1, 1))
        half = width / 2.0
        for i, (k, v) in enumerate(pairs):
            x = self.L + 10 + (i % 2) * half
            y = top - 40 - (i // 2) * 30
            self._text(x, y, k.upper(), "F1", 6.5, (0.4, 0.4, 0.4))
            value = v
            while value and _sw(value, "F2", 10) > half - 16:
                value = value[:-1]
            self._text(x, y - 12, value, "F2", 10)
        if b.get("footer"):
            self._text(self.L + 10, top - height + 8, b["footer"], "F3", 7, (0.35, 0.35, 0.35))
        self.y = top - height - 12

    def code(self, text):
        size, lead = 8.0, 10.2
        max_chars = int((self.R - self.L - 12) / (0.6 * size))
        lines = []
        for raw in text.split("\n"):
            raw = raw.replace("\t", "    ")
            while len(raw) > max_chars:
                lines.append(raw[:max_chars])
                raw = raw[max_chars:]
            lines.append(raw)
        for line in lines:
            self._need(lead)
            self._rect(self.L, self.y - lead, self.R - self.L, lead + 0.2, fill=(0.95, 0.95, 0.95))
            self._text(self.L + 6, self.y - size, line, "F5", size)
            self.y -= lead
        self.y -= 8

    def stamp(self, text, color):
        rgb = _rgb(color)
        w = _sw(text, "F2", 20) + 16
        x, y = self.R - w - 10, self.y - 10
        self.ops.append("q 0.9781 0.2079 -0.2079 0.9781 %.2f %.2f cm %s RG 1.6 w 0 -8 %.2f 30 re S "
                        "BT %s rg /F2 20 Tf 1 0 0 1 8 0 Tm %s Tj ET Q" % (x, y, _col(rgb), w, _col(rgb), _lit(text)))
        self.y -= 34

    def render(self, title, blocks, show_title):
        if title and show_title:
            for segs in _wrap([(title, "b")], self.R - self.L, 17):
                self._segments(self.L, self.y - 14, segs, 17, self.color)
                self.y -= 22
            self.y -= 8
        for b in blocks:
            t = b["t"]
            if t == "h":
                self.heading(b["text"], b["level"])
            elif t == "p":
                color = _rgb(b["color"]) if b.get("color") else (0, 0, 0)
                size = b.get("size")
                if b.get("style") == "Subtitle":
                    size, color = size or 12, (0.35, 0.35, 0.35)
                self.para(b["runs"], size=size, align=b.get("align"), indent=float(b.get("indent") or 0),
                          color=color)
            elif t in ("bul", "num"):
                self.listing(b["items"], t == "num", b.get("level", 0))
            elif t == "table":
                self.table(b)
            elif t == "kv":
                self.kv(b["pairs"], b.get("label_width", 1.15))
            elif t == "sig":
                self.sig(b)
            elif t == "card":
                self.card(b)
            elif t == "code":
                self.code(b["text"])
            elif t == "rule":
                self._need(10)
                self._line(self.L, self.y - 3, self.R, self.y - 3, 0.6)
                self.y -= 10
            elif t == "spacer":
                self.y -= b.get("pts", 8)
            elif t == "pb":
                self._new_page()
            elif t == "stamp":
                self.stamp(b["text"], b.get("color"))
            else:
                raise ValueError("unknown block type %r" % t)

    def finish(self):
        total = len(self.pages)
        for n, ops in enumerate(self.pages, 1):
            self.ops = ops
            if self.footer_text or self.page_numbers:
                self._line(self.L, 44, self.R, 44, 0.4)
            if self.footer_text:
                self._text(self.L, 33, self.footer_text, "F1", 7.5, (0.4, 0.4, 0.4))
            if self.page_numbers:
                label = "Page %d of %d" % (n, total)
                self._text(self.R - _sw(label, "F1", 7.5), 33, label, "F1", 7.5, (0.4, 0.4, 0.4))
        return self.pages


def pdf_bytes(title, blocks, *, author, created, letterhead=None, footer_text=None, header_text=None, color=None,
              subject=None, creator="Microsoft Word", producer="Microsoft Word for Microsoft 365", show_title=True,
              page_numbers=True, landscape=False, font_size=10.0, keywords=None):
    """Render blocks to a PDF. ``letterhead`` is a dict: name, optional tagline, lines (address lines shown on
    the right) and style ("band" for a coloured band, "plain" for a ruled text letterhead)."""
    created = _as_dt(created)
    size = (792.0, 612.0) if landscape else (612.0, 792.0)
    layout = _PdfLayout(size, color, letterhead, header_text, footer_text, font_size, page_numbers)
    layout.render(title, blocks, show_title)
    pages = layout.finish()

    objects = [None, None]  # 1 catalog, 2 page tree
    for _tag, base in _PDF_FONTS:
        objects.append(("<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % base).encode("ascii"))
    font_res = " ".join("/%s %d 0 R" % (tag, i + 3) for i, (tag, _b) in enumerate(_PDF_FONTS))
    kids = []
    for ops in pages:
        stream = zlib.compress("\n".join(ops).encode("latin-1"), 9)
        objects.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_id = len(objects)
        objects.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << %s >> "
                        "/ProcSet [/PDF /Text] >> /Contents %d 0 R >>" % (size[0], size[1], font_res, content_id)).encode("ascii"))
        kids.append(len(objects))
    stamp = created.strftime("D:%Y%m%d%H%M%S") + "Z"
    info = "<< /Title %s /Author %s /Creator %s /Producer %s /CreationDate (%s) /ModDate (%s)" % (
        _info_str(title or ""), _info_str(author or ""), _info_str(creator), _info_str(producer), stamp, stamp)
    if subject:
        info += " /Subject %s" % _info_str(subject)
    if keywords:
        info += " /Keywords %s" % _info_str(keywords)
    objects.append((info + " >>").encode("ascii"))
    info_id = len(objects)
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % k for k in kids), len(kids))).encode("ascii")

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n" % (len(objects) + 1))
    out.write(b"0000000000 65535 f \n")
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    doc_id = hashlib.md5(out.getvalue()).hexdigest().upper()
    out.write(("trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n" %
               (len(objects) + 1, info_id, doc_id, doc_id, xref)).encode("ascii"))
    return out.getvalue()


def write_pdf(path, title, blocks, *, author, created, letterhead=None, **kw):
    """Write a PDF. Extra keyword arguments: footer_text, header_text, color, subject, creator, producer,
    show_title, page_numbers, landscape, font_size, keywords."""
    return _write(path, pdf_bytes(title, blocks, author=author, created=created, letterhead=letterhead, **kw))


# ============================================================================ text, csv, zip
def write_text(path, text, *, newline="\r\n", encoding="utf-8", bom=False):
    """Write a text file. Windows line endings by default, since these files live on Windows shares."""
    data = text.replace("\r\n", "\n").replace("\n", newline).encode(encoding)
    if bom and encoding.lower().replace("-", "") == "utf8":
        data = b"\xef\xbb\xbf" + data
    return _write(path, data)


def csv_bytes(header, rows, *, bom=True, delimiter=","):
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
    if header:
        writer.writerow(header)
    for row in rows:
        writer.writerow(["" if v is None else v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v for v in row])
    data = buf.getvalue().encode("utf-8")
    return (b"\xef\xbb\xbf" + data) if bom else data


def write_csv(path, header, rows, *, bom=True, delimiter=","):
    return _write(path, csv_bytes(header, rows, bom=bom, delimiter=delimiter))


def write_zip(path, entries, when):
    return _write(path, zip_bytes(entries, when))


# ============================================================================ validation
def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _kids(element):
    return list(element) if element is not None else []


def _ooxml_common(path, main_type):
    """Checks shared by every OPC package. Returns (problems, zipfile, {part name: xml root})."""
    problems, roots = [], {}
    try:
        z = zipfile.ZipFile(str(path))
    except Exception as exc:  # noqa: BLE001
        return ["not a zip file: %s" % exc], None, roots
    bad = z.testzip()
    if bad:
        problems.append("corrupt member %s" % bad)
    names = z.namelist()
    if len(names) != len(set(names)):
        problems.append("duplicate member names")
    if not names or names[0] != "[Content_Types].xml":
        problems.append("[Content_Types].xml must be the first member")
    for name in names:
        if name.endswith(".xml") or name.endswith(".rels"):
            try:
                roots[name] = ET.fromstring(z.read(name))
            except ET.ParseError as exc:
                problems.append("%s: XML does not parse (%s)" % (name, exc))
    ct = roots.get("[Content_Types].xml")
    if ct is None:
        return problems + ["missing [Content_Types].xml"], z, roots
    defaults = {e.get("Extension").lower(): e.get("ContentType") for e in ct if _local(e.tag) == "Default"}
    overrides = {e.get("PartName"): e.get("ContentType") for e in ct if _local(e.tag) == "Override"}
    for part in overrides:
        if part.lstrip("/") not in names:
            problems.append("content type override for missing part %s" % part)
    for name in names:
        if name == "[Content_Types].xml":
            continue
        if "/" + name not in overrides and name.rsplit(".", 1)[-1].lower() not in defaults:
            problems.append("no content type for part %s" % name)
    for name in names:
        if not name.endswith(".rels"):
            continue
        root = roots.get(name)
        if root is None:
            continue
        folder = name.split("_rels/")[0]
        ids = set()
        for rel in root:
            if rel.get("Id") in ids:
                problems.append("%s: duplicate relationship id %s" % (name, rel.get("Id")))
            ids.add(rel.get("Id"))
            if rel.get("TargetMode") == "External":
                continue
            target = rel.get("Target")
            full = target.lstrip("/") if target.startswith("/") else folder + target
            parts = []
            for seg in full.split("/"):
                if seg == "..":
                    parts.pop()
                elif seg and seg != ".":
                    parts.append(seg)
            if "/".join(parts) not in names:
                problems.append("%s: relationship %s points at missing part %s" % (name, rel.get("Id"), target))
    root_rels = roots.get("_rels/.rels")
    main = None
    if root_rels is None:
        problems.append("missing _rels/.rels")
    else:
        for rel in root_rels:
            if rel.get("Type", "").endswith("/officeDocument"):
                main = rel.get("Target").lstrip("/")
        if main is None:
            problems.append("no officeDocument relationship")
        elif overrides.get("/" + main) != main_type:
            problems.append("main part %s has content type %s" % (main, overrides.get("/" + main)))
    for needed in ("docProps/core.xml", "docProps/app.xml"):
        if needed not in names:
            problems.append("missing %s" % needed)
    return problems, z, roots


def validate_docx(path):
    problems, z, roots = _ooxml_common(path, _WML + "document.main+xml")
    if z is None:
        return problems
    w = "{%s}" % _W
    doc, styles, numbering = roots.get("word/document.xml"), roots.get("word/styles.xml"), roots.get("word/numbering.xml")
    if doc is None or styles is None:
        return problems + ["missing word/document.xml or word/styles.xml"]
    if doc.tag != w + "document" or doc.find(w + "body") is None:
        problems.append("word/document.xml: no w:document/w:body")
    body = doc.find(w + "body")
    if body is not None:
        if len(body) == 0 or body[-1].tag != w + "sectPr":
            problems.append("w:body must end with w:sectPr")
        for child in body:
            if child.tag not in (w + "p", w + "tbl", w + "sectPr"):
                problems.append("unexpected body child %s" % _local(child.tag))
    style_ids = {s.get(w + "styleId") for s in styles.iter(w + "style")}
    for tag in ("pStyle", "tblStyle", "rStyle"):
        for el in doc.iter(w + tag):
            if el.get(w + "val") not in style_ids:
                problems.append("style %s is not defined" % el.get(w + "val"))
    for part in ("word/header1.xml", "word/footer1.xml"):
        if part in roots:
            for el in roots[part].iter(w + "pStyle"):
                if el.get(w + "val") not in style_ids:
                    problems.append("%s: style %s is not defined" % (part, el.get(w + "val")))
    num_ids = set()
    if numbering is not None:
        abstract = {a.get(w + "abstractNumId") for a in numbering.iter(w + "abstractNum")}
        for n in numbering.iter(w + "num"):
            num_ids.add(n.get(w + "numId"))
            ref = n.find(w + "abstractNumId")
            if ref is None or ref.get(w + "val") not in abstract:
                problems.append("numbering: num %s has no abstractNum" % n.get(w + "numId"))
    for el in doc.iter(w + "numId"):
        if el.get(w + "val") not in num_ids:
            problems.append("numId %s is not defined" % el.get(w + "val"))
    rels = roots.get("word/_rels/document.xml.rels")
    rel_ids = {r.get("Id") for r in rels} if rels is not None else set()
    for tag in ("headerReference", "footerReference"):
        for el in doc.iter(w + tag):
            if el.get("{%s}id" % _R) not in rel_ids:
                problems.append("%s relationship %s missing" % (tag, el.get("{%s}id" % _R)))
    for tbl in doc.iter(w + "tbl"):
        grid = tbl.find(w + "tblGrid")
        ncols = len(grid) if grid is not None else 0
        for tr in tbl.findall(w + "tr"):
            cells = tr.findall(w + "tc")
            if ncols and len(cells) != ncols:
                problems.append("table row has %d cells, grid has %d" % (len(cells), ncols))
            for tc in cells:
                if not tc.findall(w + "p"):
                    problems.append("table cell without a paragraph")
                elif tc[-1].tag != w + "p":
                    problems.append("table cell must end with a paragraph")
    z.close()
    return problems


def validate_xlsx(path):
    problems, z, roots = _ooxml_common(path, _SML + "sheet.main+xml")
    if z is None:
        return problems
    s = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    wb, styles, sst = roots.get("xl/workbook.xml"), roots.get("xl/styles.xml"), roots.get("xl/sharedStrings.xml")
    if wb is None or styles is None:
        return problems + ["missing xl/workbook.xml or xl/styles.xml"]
    rels = roots.get("xl/_rels/workbook.xml.rels")
    rel_target = {r.get("Id"): r.get("Target") for r in rels} if rels is not None else {}
    n_xf = len(_kids(styles.find(s + "cellXfs")))
    n_fonts, n_fills, n_borders = (len(_kids(styles.find(s + t))) for t in ("fonts", "fills", "borders"))
    for xf_el in _kids(styles.find(s + "cellXfs")):
        if int(xf_el.get("fontId")) >= n_fonts or int(xf_el.get("fillId")) >= n_fills or int(xf_el.get("borderId")) >= n_borders:
            problems.append("styles: xf refers to a missing font, fill or border")
    n_strings = len(sst) if sst is not None else 0
    if sst is not None and int(sst.get("uniqueCount", "0")) != n_strings:
        problems.append("sharedStrings uniqueCount does not match")
    seen = set()
    sheets = _kids(wb.find(s + "sheets"))
    if not sheets:
        problems.append("workbook has no sheets")
    for sh in sheets:
        name = sh.get("name")
        if len(name) > 31 or re.search(r"[\[\]:*?/\\]", name) or name.lower() in seen:
            problems.append("bad or duplicate sheet name %r" % name)
        seen.add(name.lower())
        target = rel_target.get(sh.get("{%s}id" % _R))
        root = roots.get("xl/" + target) if target else None
        if root is None:
            problems.append("sheet %r has no worksheet part" % name)
            continue
        order = [_local(c.tag) for c in root]
        expected = ["sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData", "sheetProtection",
                    "autoFilter", "mergeCells", "conditionalFormatting", "dataValidations", "hyperlinks",
                    "printOptions", "pageMargins", "pageSetup", "headerFooter"]
        if [t for t in expected if t in order] != order:
            problems.append("sheet %r: worksheet children out of order: %s" % (name, order))
        last_row = 0
        for row in _kids(root.find(s + "sheetData")):
            rn = int(row.get("r"))
            if rn <= last_row:
                problems.append("sheet %r: rows out of order at %d" % (name, rn))
            last_row = rn
            last_col = 0
            for c in row:
                m = re.match(r"^([A-Z]+)(\d+)$", c.get("r") or "")
                if not m or int(m.group(2)) != rn:
                    problems.append("sheet %r: bad cell reference %s" % (name, c.get("r")))
                    continue
                col = 0
                for ch in m.group(1):
                    col = col * 26 + ord(ch) - 64
                if col <= last_col:
                    problems.append("sheet %r: cells out of order at %s" % (name, c.get("r")))
                last_col = col
                if int(c.get("s", "0")) >= n_xf:
                    problems.append("sheet %r: style index out of range at %s" % (name, c.get("r")))
                v = c.find(s + "v")
                if c.get("t") == "s":
                    if v is None or not v.text.isdigit() or int(v.text) >= n_strings:
                        problems.append("sheet %r: shared string index out of range at %s" % (name, c.get("r")))
                elif v is not None and c.get("t") in (None, "n"):
                    try:
                        float(v.text)
                    except (TypeError, ValueError):
                        problems.append("sheet %r: non-numeric value in numeric cell %s" % (name, c.get("r")))
    z.close()
    return problems


def validate_pdf(path):
    """Re-parse the cross-reference table and every stream. Returns a list of problems (empty when valid)."""
    with open(str(path), "rb") as fh:
        data = fh.read()
    problems = []
    if not data.startswith(b"%PDF-1."):
        return ["missing %PDF header"]
    if not data.rstrip().endswith(b"%%EOF"):
        problems.append("missing %%EOF")
    m = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", data)
    if not m:
        return problems + ["no startxref"]
    xref = int(m.group(1))
    if data[xref:xref + 4] != b"xref":
        return problems + ["startxref does not point at the xref table"]
    head = re.match(rb"xref\r?\n(\d+) (\d+)\r?\n", data[xref:])
    if not head:
        return problems + ["malformed xref header"]
    first, count = int(head.group(1)), int(head.group(2))
    pos = xref + head.end()
    offsets = {}
    for i in range(count):
        entry = data[pos + 20 * i:pos + 20 * i + 20]
        if not re.match(rb"^\d{10} \d{5} [nf][ \r][\r\n]$", entry):
            problems.append("malformed xref entry %d" % (first + i))
            continue
        if entry[17:18] == b"n":
            offsets[first + i] = int(entry[:10])
    for num, off in sorted(offsets.items()):
        if not data[off:off + 24].startswith(b"%d 0 obj" % num):
            problems.append("xref offset for object %d is wrong" % num)
    trailer = data[pos + 20 * count:]
    size = re.search(rb"/Size (\d+)", trailer)
    if not size or int(size.group(1)) != count:
        problems.append("trailer /Size does not match the xref table")
    for key in (b"/Root", b"/Info"):
        ref = re.search(key + rb" (\d+) 0 R", trailer)
        if not ref or int(ref.group(1)) not in offsets:
            problems.append("trailer %s is missing or dangling" % key.decode())
    n_pages = 0
    for num, off in sorted(offsets.items()):
        end = data.find(b"endobj", off)
        body = data[off:end]
        for ref in re.findall(rb"(\d+) 0 R", body.split(b"stream", 1)[0]):
            if int(ref) not in offsets:
                problems.append("object %d refers to missing object %s" % (num, ref.decode()))
        if b"/Type /Page " in body or body.rstrip().endswith(b"/Type /Page"):
            n_pages += 1
        sm = re.search(rb"/Length (\d+)[^>]*>>\s*stream\r?\n", body)
        if sm:
            raw = body[sm.end():sm.end() + int(sm.group(1))]
            if not body[sm.end() + int(sm.group(1)):].lstrip().startswith(b"endstream"):
                problems.append("object %d: /Length does not match the stream" % num)
            if b"/FlateDecode" in body[:sm.end()]:
                try:
                    zlib.decompress(raw)
                except zlib.error as exc:
                    problems.append("object %d: stream does not inflate (%s)" % (num, exc))
    pages = re.search(rb"/Type /Pages /Kids \[([^\]]*)\] /Count (\d+)", data)
    if not pages:
        problems.append("no page tree")
    elif int(pages.group(2)) != n_pages or len(re.findall(rb"\d+ 0 R", pages.group(1))) != n_pages:
        problems.append("page count mismatch")
    if n_pages == 0:
        problems.append("no pages")
    return problems


def validate_zip(path):
    try:
        with zipfile.ZipFile(str(path)) as z:
            bad = z.testzip()
            if bad:
                return ["corrupt member %s" % bad]
            if not z.namelist():
                return ["empty archive"]
    except Exception as exc:  # noqa: BLE001
        return ["not a zip file: %s" % exc]
    return []


def validate_file(path):
    """Structural validation by extension. Unknown extensions return no problems."""
    name = str(path).lower()
    if name.endswith(".docx"):
        return validate_docx(path)
    if name.endswith(".xlsx"):
        return validate_xlsx(path)
    if name.endswith(".pdf"):
        return validate_pdf(path)
    if name.endswith(".zip"):
        return validate_zip(path)
    return []


def ooxml_text(data):
    """All text held in a .docx or .xlsx (bytes): the concatenated character data of every XML part."""
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            if name.endswith(".xml"):
                try:
                    root = ET.fromstring(z.read(name))
                except ET.ParseError:
                    continue
                out.append(" ".join(t for t in root.itertext() if t))
    return "\n".join(out)


def pdf_text(data):
    """Text drawn by a PDF produced by this module (bytes): the decoded operands of every Tj operator."""
    out = []
    for m in re.finditer(rb"/Length (\d+)[^>]*/FlateDecode[^>]*>>\s*stream\r?\n", data):
        raw = data[m.end():m.end() + int(m.group(1))]
        try:
            content = zlib.decompress(raw)
        except zlib.error:
            continue
        line = []
        for s in re.finditer(rb"\(((?:\\.|[^\\()])*)\) Tj", content):
            text = re.sub(rb"\\([0-7]{3})", lambda o: bytes([int(o.group(1), 8)]), s.group(1))
            text = re.sub(rb"\\(.)", rb"\1", text)
            line.append(text.decode("cp1252", "replace"))
        out.append(" ".join(line))
    return "\n".join(out)
