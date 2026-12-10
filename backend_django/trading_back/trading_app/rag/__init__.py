"""
Retrieval-augmented generation for Hermes / QuantLens.

    ingest:   SEC EDGAR / local files -> chunking -> embeddings -> doc_chunk (pgvector)
    answer:   question -> embedding -> cosine search -> strategy outputs + excerpts -> Ollama
"""
