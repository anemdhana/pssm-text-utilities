"""Write a Kindle-sized Word book from shaped readings.

The page is 6 by 9 inches, with Georgia body text, so the file can be edited
in Google Drive and exported as PDF.
"""

from __future__ import annotations

import html
import io
import re
from html.parser import HTMLParser

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

_INK = RGBColor(0x2C, 0x24, 0x1C)
_BROWN = RGBColor(0x6E, 0x4A, 0x25)


def chapter_heading(fragment: str, source_name: str, book_title: str = "") -> tuple[str, str]:
    """Return the chapter title and the first tag to omit so it is not repeated."""

    def inner(tag: str) -> str:
        match = re.search(rf"(?is)<{tag}[^>]*>(.*?)</{tag}>", fragment)
        if not match:
            return ""
        text = re.sub(r"(?is)<[^>]+>", "", match.group(1))
        return html.unescape(re.sub(r"\s+", " ", text)).strip()

    h1 = inner("h1")
    if h1 and h1.casefold() != (book_title or "").strip().casefold():
        return h1, "h1"
    if h1:
        return h1, "h1"
    h2 = inner("h2")
    if h2:
        return h2, "h2"
    stem = re.sub(r"-(kindle|clip|beautify|format).*$", "", source_name.rsplit(".", 1)[0], flags=re.I)
    stem = stem.replace("-", " ").replace("_", " ").strip()
    return stem or "Chapter", ""


def front_labels(lang: str, sample: str) -> tuple[str, str]:
    telugu = sum(1 for char in sample if "\u0c00" <= char <= "\u0c7f")
    kannada = sum(1 for char in sample if "\u0c80" <= char <= "\u0cff")
    hindi = sum(1 for char in sample if "\u0900" <= char <= "\u097f")
    if lang == "hi" or hindi > telugu and hindi > kannada and hindi > 20:
        return "परिचय", "विषय सूची"
    if lang == "te" or (telugu >= kannada and telugu > 20):
        return "పరిచయం", "విషయ సూచిక"
    if lang == "kn" or kannada > 20:
        return "ಪರಿಚಯ", "ವಿಷಯ ಸೂಚಿ"
    return "Introduction", "Contents"


def introduction_for(title: str, chapters: list[dict[str, str]], lang: str) -> str:
    from beautify_reading import BeautifyError, OutputCut, _gemini, api_key_from_env
    from kindle_html import _output_rule

    key = api_key_from_env()
    if not key:
        raise BeautifyError("Add GEMINI_API_KEY to the .env file beside this project, then prepare the file again.")
    notes = []
    for chapter in chapters:
        plain = re.sub(r"(?is)<[^>]+>", " ", chapter.get("html") or "")
        plain = re.sub(r"\s+", " ", html.unescape(plain)).strip()
        words = plain.split()
        excerpt = " ".join(words[:160])
        notes.append(f"{chapter.get('title') or 'Chapter'}\n{excerpt}")
    system = (
        "Write the introduction for this book.\n\n"
        f"The book title is: {title.strip() or 'Reading'}\n\n"
        "Use the chapter notes below. Write four to six paragraphs that open the book: "
        "what it is about, and what each chapter takes up, in order. Keep the original context. "
        "Do not add a teaching that is not in the notes. Do not name a speaker. "
        "Do not add a heading. Do not add a table of contents. "
        "Plain paragraphs, separated by a blank line.\n\n"
        f"{_output_rule(lang if lang in {'en', 'hi'} else 'original')}"
    )
    notes_text = "\n\n".join(notes)
    try:
        raw = _gemini(notes_text, key, system, max_output_tokens=4096, temperature=0.3)
    except OutputCut:
        raw = _gemini(
            notes_text,
            key,
            system + "\nWrite three short paragraphs only. Do not retell every chapter in full.",
            max_output_tokens=4096,
            temperature=0.3,
        )
    text = raw.strip()
    text = re.sub(r"^```(?:text|markdown)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    text = re.sub(r"(?is)<[^>]+>", "", text)
    paragraphs = [re.sub(r"\s+", " ", part).strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    if not paragraphs:
        raise BeautifyError("The introduction came back empty. Prepare the book again.")
    return "\n\n".join(paragraphs)


class _Blocks(HTMLParser):
    def __init__(self, skip_tag: str = "") -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self._skip_tag = skip_tag
        self._skipped = False
        self._block: dict | None = None
        self._lists: list[dict] = []
        self._divs: list[str] = []
        self._quote = 0
        self._center = 0
        self._bold = 0
        self._italic = 0
        self._in_li = 0
        self._ignore = 0

    def _flags(self) -> dict:
        flags = {}
        if self._quote:
            flags["quote"] = True
        if self._center:
            flags["center"] = True
        if self._lists:
            flags["indent"] = 0.2 * len(self._lists)
        return flags

    def _start(self, kind: str, **extra) -> None:
        self._end()
        self._block = {"kind": kind, "runs": [], **self._flags(), **extra}

    def _end(self) -> None:
        block = self._block
        self._block = None
        if not block:
            return
        if not any(str(run.get("text") or "").strip() for run in block["runs"]):
            return
        self.blocks.append(block)

    def _text(self, text: str) -> None:
        if self._ignore or not text:
            return
        if self._block is None:
            if not text.strip():
                return
            self._start("p")
        self._block["runs"].append({
            "text": text,
            "bold": self._bold > 0,
            "italic": self._italic > 0 or self._quote > 0,
        })

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in {"script", "style"}:
            self._ignore += 1
            return
        if self._ignore:
            return
        classes = ""
        for key, value in attrs:
            if key == "class" and value:
                classes = value
        if tag == "div":
            names = classes.split()
            kind = "quote" if "quote-box" in names else "center" if "closing" in names else ""
            self._divs.append(kind)
            if kind == "quote":
                self._quote += 1
            elif kind == "center":
                self._center += 1
            return
        if tag in {"strong", "b"}:
            self._bold += 1
            return
        if tag in {"em", "i"}:
            self._italic += 1
            return
        if tag == "br":
            if self._block is not None:
                self._block["runs"].append({"break": True, "text": "", "bold": False, "italic": False})
            return
        if tag in {"ul", "ol"}:
            self._end()
            self._lists.append({"kind": tag, "n": 0})
            return
        if tag == "li":
            kind = self._lists[-1]["kind"] if self._lists else "ul"
            if kind == "ol" and self._lists:
                self._lists[-1]["n"] += 1
                prefix = f"{self._lists[-1]['n']}. "
            else:
                prefix = "• "
            self._in_li += 1
            self._start("p", prefix=prefix)
            return
        if tag in {"h1", "h2", "h3", "p", "blockquote"}:
            if tag == "p" and self._in_li:
                self._text(" ")
                return
            if tag == self._skip_tag and not self._skipped:
                self._skipped = True
                self._start(tag)
                self._block["drop"] = True
                return
            self._start("h2" if tag == "blockquote" else tag)
            return

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"script", "style"} and self._ignore:
            self._ignore -= 1
            return
        if self._ignore:
            return
        if tag == "div":
            self._end()
            if self._divs:
                kind = self._divs.pop()
                if kind == "quote" and self._quote:
                    self._quote -= 1
                elif kind == "center" and self._center:
                    self._center -= 1
            return
        if tag in {"strong", "b"} and self._bold:
            self._bold -= 1
            return
        if tag in {"em", "i"} and self._italic:
            self._italic -= 1
            return
        if tag in {"ul", "ol"} and self._lists:
            self._end()
            self._lists.pop()
            return
        if tag == "li" and self._in_li:
            self._in_li -= 1
            self._end()
            return
        if tag in {"h1", "h2", "h3", "p", "blockquote"}:
            if tag == "p" and self._in_li:
                return
            self._end()

    def handle_data(self, data: str) -> None:
        self._text(data)


def html_blocks(fragment: str, skip_tag: str = "") -> list[dict]:
    parser = _Blocks(skip_tag)
    parser.feed(fragment)
    parser._end()
    return [block for block in parser.blocks if not block.get("drop")]


def _set_run_font(run, size: float, *, bold: bool = False, italic: bool = False, color: RGBColor = _INK) -> None:
    run.bold = bold
    run.italic = italic
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.name = "Georgia"
    r_pr = run._element.get_or_add_rPr()
    fonts = r_pr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        r_pr.append(fonts)
    fonts.set(qn("w:ascii"), "Georgia")
    fonts.set(qn("w:hAnsi"), "Georgia")
    fonts.set(qn("w:cs"), "Nirmala UI")
    fonts.set(qn("w:eastAsia"), "Nirmala UI")


def _style_font(style, size: float, *, bold: bool = False) -> None:
    style.font.name = "Georgia"
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.color.rgb = _INK
    r_pr = style.element.get_or_add_rPr()
    fonts = r_pr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        r_pr.append(fonts)
    fonts.set(qn("w:ascii"), "Georgia")
    fonts.set(qn("w:hAnsi"), "Georgia")
    fonts.set(qn("w:cs"), "Nirmala UI")
    fonts.set(qn("w:eastAsia"), "Nirmala UI")


def _bookmark(paragraph, name: str, ident: int) -> None:
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(ident))
    start.set(qn("w:name"), name)
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(ident))
    paragraph._p.insert(0, start)
    paragraph._p.append(end)


def _link(paragraph, anchor: str, text: str, size: float) -> None:
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("w:anchor"), anchor)
    run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "6E4A25")
    r_pr.append(color)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    r_pr.append(underline)
    fonts = OxmlElement("w:rFonts")
    fonts.set(qn("w:ascii"), "Georgia")
    fonts.set(qn("w:hAnsi"), "Georgia")
    fonts.set(qn("w:cs"), "Nirmala UI")
    r_pr.append(fonts)
    size_el = OxmlElement("w:sz")
    size_el.set(qn("w:val"), str(int(size * 2)))
    r_pr.append(size_el)
    size_cs = OxmlElement("w:szCs")
    size_cs.set(qn("w:val"), str(int(size * 2)))
    r_pr.append(size_cs)
    run.append(r_pr)
    text_el = OxmlElement("w:t")
    text_el.set(qn("xml:space"), "preserve")
    text_el.text = text
    run.append(text_el)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def _write_runs(paragraph, runs: list[dict], size: float) -> None:
    for item in runs:
        if item.get("break"):
            paragraph.add_run().add_break()
            continue
        run = paragraph.add_run(item.get("text") or "")
        _set_run_font(run, size, bold=bool(item.get("bold")), italic=bool(item.get("italic")))


def _prepare(document: Document) -> None:
    normal = document.styles["Normal"]
    _style_font(normal, 13)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.line_spacing = 1.4
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    for name, size, before, after in (
        ("Heading 1", 20, 0, 10),
        ("Heading 2", 16, 12, 4),
        ("Heading 3", 13, 10, 2),
    ):
        style = document.styles[name]
        _style_font(style, size, bold=True)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.line_spacing = 1.15
        style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
        style.paragraph_format.page_break_before = name == "Heading 1"
    section = document.sections[0]
    section.page_width = Inches(6)
    section.page_height = Inches(9)
    section.left_margin = Inches(0.65)
    section.right_margin = Inches(0.65)
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.7)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _page_field(footer)


def _page_field(paragraph) -> None:
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run = paragraph.add_run()
    run._r.append(begin)
    _set_run_font(run, 10, color=_BROWN)
    run2 = paragraph.add_run()
    run2._r.append(instr)
    _set_run_font(run2, 10, color=_BROWN)
    run3 = paragraph.add_run()
    run3._r.append(end)
    _set_run_font(run3, 10, color=_BROWN)


def build_book(title: str, chapters: list[dict[str, str]], introduction: str, lang: str) -> bytes:
    if not chapters:
        raise ValueError("Choose a file.")
    sample = "\n".join(chapter.get("html") or "" for chapter in chapters)
    intro_label, contents_label = front_labels(lang, sample)
    parsed = []
    ident = 1
    for index, chapter in enumerate(chapters, start=1):
        heading = (chapter.get("title") or "").strip()
        skip = chapter.get("skip") or ""
        if not heading:
            heading, skip = chapter_heading(chapter.get("html") or "", chapter.get("source") or "", title)
        blocks = html_blocks(chapter.get("html") or "", skip)
        sections = []
        for block in blocks:
            if block["kind"] == "h2":
                ident += 1
                block["bookmark"] = f"s{ident}"
                block["mark"] = ident
                sections.append(block)
        ident += 1
        parsed.append({
            "title": heading,
            "bookmark": f"c{index}",
            "mark": ident,
            "blocks": blocks,
            "sections": sections,
        })

    document = Document()
    _prepare(document)
    core = document.core_properties
    core.title = title.strip() or parsed[0]["title"]
    book_title = core.title

    title_par = document.add_paragraph()
    title_par.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_par.paragraph_format.space_before = Pt(84)
    title_par.paragraph_format.space_after = Pt(0)
    _set_run_font(title_par.add_run(book_title), 22, bold=True)

    intro_heading = document.add_paragraph(intro_label, style="Heading 1")
    _bookmark(intro_heading, "intro", 0)
    for part in [piece.strip() for piece in introduction.split("\n\n") if piece.strip()]:
        paragraph = document.add_paragraph()
        _set_run_font(paragraph.add_run(part), 13)

    document.add_paragraph(contents_label, style="Heading 1")
    intro_line = document.add_paragraph()
    intro_line.paragraph_format.space_after = Pt(4)
    _link(intro_line, "intro", intro_label, 13)
    for chapter in parsed:
        line = document.add_paragraph()
        line.paragraph_format.space_after = Pt(2)
        _link(line, chapter["bookmark"], chapter["title"], 13)
        for section in chapter["sections"]:
            sub = document.add_paragraph()
            sub.paragraph_format.left_indent = Inches(0.25)
            sub.paragraph_format.space_after = Pt(1)
            label = "".join(run.get("text") or "" for run in section["runs"]).strip()
            if label:
                _link(sub, section["bookmark"], label, 12)

    for chapter in parsed:
        heading = document.add_paragraph(chapter["title"], style="Heading 1")
        _bookmark(heading, chapter["bookmark"], chapter["mark"])
        for block in chapter["blocks"]:
            kind = "h2" if block["kind"] == "h1" else block["kind"]
            style = {"h2": "Heading 2", "h3": "Heading 3"}.get(kind)
            paragraph = document.add_paragraph(style=style) if style else document.add_paragraph()
            if block.get("bookmark"):
                _bookmark(paragraph, block["bookmark"], block["mark"])
            if block.get("center"):
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            if block.get("indent"):
                paragraph.paragraph_format.left_indent = Inches(block["indent"])
            if block.get("quote"):
                paragraph.paragraph_format.left_indent = Inches(0.2)
            size = 16 if kind == "h2" else 13
            runs = list(block["runs"])
            if block.get("prefix"):
                runs = [{"text": block["prefix"], "bold": False, "italic": False}] + runs
            _write_runs(paragraph, runs, size if not style else size)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def book_filename(title: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', " ", title).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return f"{cleaned or 'Reading'} - book.docx"
