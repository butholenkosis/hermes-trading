"""All RAG settings, read from environment variables (or backend .env)."""
import os

# Embeddings
EMBEDDING_BACKEND = os.getenv('EMBEDDING_BACKEND', 'sentence-transformers')  # or 'hashing' (tests only)
EMBEDDING_MODEL = os.getenv('EMBEDDING_MODEL', 'sentence-transformers/all-MiniLM-L6-v2')

# Local LLM through Ollama
OLLAMA_URL = os.getenv('OLLAMA_URL', 'http://localhost:11434').rstrip('/')
OLLAMA_MODEL = os.getenv('OLLAMA_MODEL', 'llama3')
OLLAMA_TIMEOUT = int(os.getenv('OLLAMA_TIMEOUT', '180'))

# SEC EDGAR requires a descriptive User-Agent with a contact email
SEC_USER_AGENT = os.getenv('SEC_USER_AGENT', '')

# Retrieval
TOP_K = int(os.getenv('RAG_TOP_K', '6'))
MAX_DISTANCE = float(os.getenv('RAG_MAX_DISTANCE', '0.85'))  # cosine distance (1 - similarity); drops near-unrelated chunks
