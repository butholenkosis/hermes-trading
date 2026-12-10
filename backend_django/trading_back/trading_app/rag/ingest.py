"""Store documents and their embedded chunks in Postgres."""
import hashlib
from datetime import date
from pathlib import Path

from django.db import connection, transaction

from ..models import DocChunk, Document
from . import chunking, edgar
from .embeddings import embed_texts


def _embedding_text(doc, chunk):
    # Prefixing ticker/form/section helps the embedding place the chunk correctly
    head = ' '.join(x for x in [doc.symbol, doc.doc_type, chunk.section] if x)
    return f'{head}: {chunk.content}' if head else chunk.content


@transaction.atomic
def store_document(*, symbol, doc_type, title, source_id, chunks, source_url='', filed_date=None,
                   replace=False):
    """Create a Document and its DocChunks. Returns (document, created_bool)."""
    existing = Document.objects.filter(source_id=source_id).first()
    if existing and not replace:
        return existing, False
    if existing:
        existing.delete()
    if not chunks:
        raise ValueError(f'No text chunks extracted from {title}')
    doc = Document.objects.create(symbol=(symbol or '').upper(), doc_type=doc_type, title=title[:300],
                                  source_id=source_id, source_url=source_url, filed_date=filed_date)
    vectors = embed_texts([_embedding_text(doc, c) for c in chunks])
    DocChunk.objects.bulk_create([
        DocChunk(document=doc, symbol=doc.symbol, chunk_index=c.index, section=c.section[:120],
                 content=c.content, token_count=c.word_count, embedding=v)
        for c, v in zip(chunks, vectors)
    ], batch_size=500)
    return doc, True


def ingest_edgar(symbols, forms=('10-K', '10-Q'), per_form=1, sections='default', max_chunks=150,
                 replace=False, log=print):
    """Download recent filings from SEC EDGAR and store them. Returns a summary dict."""
    keep = set(chunking.DEFAULT_SECTIONS) if sections == 'default' else None
    summary = {'documents': 0, 'chunks': 0, 'skipped': [], 'errors': []}
    for symbol in symbols:
        symbol = symbol.upper()
        try:
            filings = edgar.list_filings(symbol, forms=forms, per_form=per_form)
        except edgar.EdgarError as e:
            summary['errors'].append(f'{symbol}: {e}')
            log(f'  {symbol}: {e}')
            continue
        if not filings:
            summary['skipped'].append(symbol)
            log(f'  {symbol}: no {"/".join(forms)} filings on EDGAR (ETFs file none), skipped')
            continue
        for f in filings:
            if Document.objects.filter(source_id=f.accession).exists() and not replace:
                log(f'  {symbol} {f.form} {f.filed}: already stored')
                continue
            try:
                html = edgar.fetch_filing_html(f)
                chunks = chunking.chunk_filing_html(html, sections=keep, max_chunks=max_chunks)
                if not chunks and keep is not None:  # unusual layout: fall back to the whole filing
                    chunks = chunking.chunk_filing_html(html, sections=None, max_chunks=max_chunks)
                doc, _ = store_document(
                    symbol=symbol, doc_type=f.form, source_id=f.accession, source_url=f.url,
                    title=f'{f.company} {f.form} filed {f.filed}', chunks=chunks,
                    filed_date=date.fromisoformat(f.filed), replace=replace)
                summary['documents'] += 1
                summary['chunks'] += len(chunks)
                log(f'  {symbol} {f.form} {f.filed}: {len(chunks)} chunks')
            except Exception as e:  # keep going with the other filings
                summary['errors'].append(f'{symbol} {f.form}: {e}')
                log(f'  {symbol} {f.form}: FAILED - {e}')
    _analyze()
    return summary


def ingest_file(path, *, symbol='', doc_type='other', title=None, max_chunks=None, replace=False):
    """Local PDF / HTML / TXT / MD file (index methodology, announcements, Kaggle text)."""
    path = Path(path)
    raw = path.read_bytes()
    source_id = 'sha256:' + hashlib.sha256(raw).hexdigest()
    suffix = path.suffix.lower()
    if suffix == '.pdf':
        chunks = chunking.chunk_pdf(path, max_chunks=max_chunks)
    elif suffix in ('.htm', '.html'):
        chunks = chunking.chunk_filing_html(raw.decode('utf-8', 'ignore'), max_chunks=max_chunks)
    else:
        chunks = chunking.chunk_text(raw.decode('utf-8', 'ignore'), max_chunks=max_chunks)
    doc, created = store_document(symbol=symbol, doc_type=doc_type, title=title or path.stem,
                                  source_id=source_id, chunks=chunks, replace=replace)
    _analyze()
    return doc, created, len(chunks)


def _analyze():
    if connection.vendor == 'postgresql':
        with connection.cursor() as cur:
            cur.execute('ANALYZE doc_chunk; ANALYZE rag_document;')
