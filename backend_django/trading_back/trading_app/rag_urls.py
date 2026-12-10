from django.urls import path

from . import rag_views

urlpatterns = [
    path('ask/', rag_views.ask, name='rag-ask'),
    path('signal-brief/<int:signal_id>/', rag_views.signal_brief, name='rag-signal-brief'),
    path('documents/', rag_views.documents, name='rag-documents'),
    path('status/', rag_views.rag_status, name='rag-status'),
    path('history/', rag_views.history, name='rag-history'),
    path('ingest/', rag_views.start_ingest, name='rag-ingest'),
]
