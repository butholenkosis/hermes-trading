"""Vector search over doc_chunk with pgvector cosine distance."""
from django.db.models import Q
from pgvector.django import CosineDistance

from ..models import DocChunk
from . import config
from .embeddings import embed_query


def search(query, symbol=None, k=None, doc_types=None, include_index_docs=True, max_distance=None):
    """
    Return the k most similar chunks as dicts, best first.

    symbol: limit to one ticker's filings (plus index-wide docs such as methodology
    PDFs when include_index_docs is True).
    """
    k = k or config.TOP_K
    if max_distance is None:
        # The hashing test embedder scores everything low, so only cut off real-model results
        max_distance = 2.0 if config.EMBEDDING_BACKEND == 'hashing' else config.MAX_DISTANCE
    qs = DocChunk.objects.select_related('document')
    if symbol:
        cond = Q(symbol=symbol.upper())
        if include_index_docs:
            cond |= Q(symbol='')
        qs = qs.filter(cond)
    if doc_types:
        qs = qs.filter(document__doc_type__in=doc_types)
    qvec = embed_query(query)
    rows = qs.annotate(distance=CosineDistance('embedding', qvec)).order_by('distance')[:k]
    return [_as_dict(c) for c in rows if c.distance <= max_distance]


def _as_dict(c):
    d = c.document
    return {
        'chunk_id': c.id,
        'symbol': c.symbol or 'INDEX',
        'doc_type': d.doc_type,
        'title': d.title,
        'filed_date': d.filed_date.isoformat() if d.filed_date else None,
        'section': c.section,
        'url': d.source_url,
        'similarity': round(1 - float(c.distance), 3),
        'content': c.content,
    }


def merge(*result_lists, limit=8):
    """Combine several searches, dropping duplicates, keeping the best similarity first."""
    seen, out = set(), []
    for r in sorted((x for lst in result_lists for x in lst), key=lambda x: -x['similarity']):
        if r['chunk_id'] not in seen:
            seen.add(r['chunk_id'])
            out.append(r)
    return out[:limit]
