"""
Turn filings (HTML) and other documents (PDF/text) into clean, paragraph-sized chunks.

Each chunk keeps the filing section it came from ("Item 1A. Risk Factors" etc.),
so answers can say where a clause was found.
"""
import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

# 10-K / 10-Q sections worth embedding by default. Financial statement tables,
# exhibits and signatures add thousands of low-value chunks.
DEFAULT_SECTIONS = {
    '1': 'Item 1. Business',
    '1A': 'Item 1A. Risk Factors',
    '2': 'Item 2. Management\'s Discussion and Analysis',  # 10-Q Part I numbering
    '5': 'Item 5. Market for Common Equity',
    '7': 'Item 7. Management\'s Discussion and Analysis',
    '7A': 'Item 7A. Market Risk',
}

_ITEM_RE = re.compile(r'^\s*item\s+(\d{1,2}[a-c]?)\s*[\.:\-—–]?\s*(.{0,100})$', re.I)
_BLOCK_TAGS = ['p', 'div', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'br', 'table', 'section']
_WS = re.compile(r'[ \t ​]+')
_SENT = re.compile(r'(?<=[.!?])\s+(?=[A-Z(])')


@dataclass
class Chunk:
    index: int
    section: str
    content: str

    @property
    def word_count(self):
        return len(self.content.split())


def html_to_paragraphs(html):
    """Filing HTML -> list of paragraph strings (inline XBRL markup removed)."""
    soup = BeautifulSoup(html, 'html.parser')
    for tag in soup(['script', 'style', 'head', 'title']):
        tag.decompose()
    for tag in soup.find_all(re.compile(r'^ix:header$', re.I)):
        tag.decompose()
    for tag in soup.find_all(_BLOCK_TAGS):
        tag.insert_after('\n\n')
    text = soup.get_text('')
    return text_to_paragraphs(text)


def text_to_paragraphs(text):
    paras = []
    for block in re.split(r'\n\s*\n', text):
        line = _WS.sub(' ', block.replace('\n', ' ')).strip()
        if line:
            paras.append(line)
    return paras


def _is_prose(p):
    """Drop page numbers, table cells full of numbers and other noise."""
    words = p.split()
    if len(words) < 8:
        return False
    letters = sum(c.isalpha() for c in p)
    return letters / max(len(p), 1) > 0.55


def _split_long(p, max_words):
    if len(p.split()) <= max_words:
        return [p]
    out, cur = [], []
    for sent in _SENT.split(p):
        if cur and len(' '.join(cur + [sent]).split()) > max_words:
            out.append(' '.join(cur))
            cur = []
        cur.append(sent)
    if cur:
        out.append(' '.join(cur))
    return out


def chunk_paragraphs(paragraphs, sections=None, target_words=180, max_words=260,
                     max_chunks=None, default_section=''):
    """
    Group paragraphs into ~target_words chunks, never crossing a section heading.

    sections: set of item codes to keep (e.g. {'1A', '7'}); None keeps everything.
    """
    chunks, buf = [], []
    section_code, section_name = None, default_section

    def flush():
        if buf:
            chunks.append(Chunk(len(chunks), section_name, ' '.join(buf)))
            buf.clear()

    for p in paragraphs:
        m = _ITEM_RE.match(p) if len(p) < 140 else None
        if m and m.group(2)[:1].islower():
            m = None  # "Item 7 of this report ..." is a sentence, not a heading
        if m:
            flush()
            section_code = m.group(1).upper()
            title = m.group(2).strip(' .')
            section_name = f"Item {section_code}. {title}".strip() if title else \
                DEFAULT_SECTIONS.get(section_code, f"Item {section_code}")
            continue
        if sections is not None and section_code not in sections:
            continue
        if not _is_prose(p):
            continue
        for piece in _split_long(p, max_words):
            if buf and len(' '.join(buf + [piece]).split()) > target_words:
                flush()
            buf.append(piece)
        if max_chunks and len(chunks) >= max_chunks:
            break
    flush()
    return chunks[:max_chunks] if max_chunks else chunks


def chunk_filing_html(html, sections=None, max_chunks=None):
    return chunk_paragraphs(html_to_paragraphs(html), sections=sections, max_chunks=max_chunks)


def chunk_pdf(path, max_chunks=None):
    """PDF (e.g. S&P / Nasdaq index methodology) -> chunks; section = page number."""
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    chunks = []
    for page_no, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ''
        # PDFs break lines inside paragraphs; blank lines are rare, so split on sentence ends + newlines
        paras = text_to_paragraphs(re.sub(r'(?<![.:;])\n(?!\n)', ' ', text))
        for c in chunk_paragraphs(paras, default_section=f'Page {page_no}'):
            chunks.append(Chunk(len(chunks), c.section, c.content))
        if max_chunks and len(chunks) >= max_chunks:
            break
    return chunks[:max_chunks] if max_chunks else chunks


def chunk_text(text, max_chunks=None):
    return chunk_paragraphs(text_to_paragraphs(text), max_chunks=max_chunks)
