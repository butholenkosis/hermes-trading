"""
RAG API
    POST /api/rag/ask/                      {question, symbol?, signal_id?, k?}      Premium
    POST /api/rag/signal-brief/<signal_id>/ {question?, effective_date?}             Premium
    GET  /api/rag/documents/?symbol=AAPL                                             Premium
    GET  /api/rag/status/                                                            any user
    GET  /api/rag/history/                                                           Premium
    POST /api/rag/ingest/                   {symbols:[..], forms?:[..], per_form?}   Admin
    GET  /api/strategy-metrics/?symbol=AAPL                                          Premium
"""
import threading
from datetime import date

from django.db import close_old_connections
from django.db.models import Count, Max
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import DocChunk, Document, RagQuery, Signal, StrategyMetrics
from .permissions import IsPremium, IsSystemAdmin
from .rag import embeddings, ingest, llm, service

_ingest_job = {'running': False, 'last': None}


@api_view(['POST'])
@permission_classes([IsPremium])
def ask(request):
    question = (request.data.get('question') or '').strip()
    if not question:
        return Response({'error': 'question is required'}, status=status.HTTP_400_BAD_REQUEST)
    signal = None
    if request.data.get('signal_id'):
        signal = Signal.objects.filter(id=request.data['signal_id'], user=request.user).first()
    k = min(int(request.data.get('k') or 6), 12)
    result = service.ask(question, symbol=request.data.get('symbol'), user=request.user, signal=signal, k=k)
    return Response(result)


@api_view(['POST'])
@permission_classes([IsPremium])
def signal_brief(request, signal_id):
    signal = Signal.objects.filter(id=signal_id, user=request.user).first()
    if signal is None:
        return Response({'error': 'Signal not found'}, status=status.HTTP_404_NOT_FOUND)
    eff = request.data.get('effective_date')
    try:
        eff = date.fromisoformat(eff) if eff else None
    except ValueError:
        return Response({'error': 'effective_date must be YYYY-MM-DD'}, status=status.HTTP_400_BAD_REQUEST)
    return Response(service.signal_brief(signal, user=request.user,
                                         question=request.data.get('question'), effective_date=eff))


@api_view(['GET'])
@permission_classes([IsPremium])
def documents(request):
    qs = Document.objects.annotate(chunks_count=Count('chunks'))
    if request.query_params.get('symbol'):
        qs = qs.filter(symbol=request.query_params['symbol'].upper())
    return Response([{
        'id': d.id, 'symbol': d.symbol or 'INDEX', 'doc_type': d.doc_type, 'title': d.title,
        'filed_date': d.filed_date, 'url': d.source_url, 'chunks': d.chunks_count,
    } for d in qs[:300]])


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def rag_status(request):
    by_symbol = (DocChunk.objects.values('symbol').annotate(chunks=Count('id'))
                 .order_by('symbol'))
    return Response({
        'documents': Document.objects.count(),
        'chunks': DocChunk.objects.count(),
        'symbols': [{'symbol': r['symbol'] or 'INDEX', 'chunks': r['chunks']} for r in by_symbol],
        'embedding_model': embeddings.backend_name(),
        'ollama': llm.status(),
        'ingest_job': _ingest_job,
        'role': request.user.role,
        'can_use_rag': request.user.is_premium,
        'can_ingest': request.user.is_system_admin,
    })


@api_view(['GET'])
@permission_classes([IsPremium])
def history(request):
    qs = RagQuery.objects.filter(user=request.user)[:30]
    return Response([{'id': q.id, 'symbol': q.symbol, 'question': q.question, 'answer': q.answer,
                      'model': q.model, 'created_at': q.created_at} for q in qs])


@api_view(['POST'])
@permission_classes([IsSystemAdmin])
def start_ingest(request):
    symbols = [s.strip().upper() for s in request.data.get('symbols', []) if s.strip()]
    if not symbols:
        return Response({'error': 'symbols is required'}, status=status.HTTP_400_BAD_REQUEST)
    if _ingest_job['running']:
        return Response({'error': 'An ingestion job is already running'}, status=status.HTTP_409_CONFLICT)
    forms = tuple(request.data.get('forms') or ('10-K', '10-Q'))
    per_form = int(request.data.get('per_form') or 1)

    def work():
        close_old_connections()
        _ingest_job.update(running=True, last={'symbols': symbols, 'log': []})
        try:
            summary = ingest.ingest_edgar(symbols, forms=forms, per_form=per_form,
                                          log=_ingest_job['last']['log'].append)
            _ingest_job['last'].update(summary)
        except Exception as e:
            _ingest_job['last']['errors'] = [str(e)]
        finally:
            _ingest_job['running'] = False
            close_old_connections()

    threading.Thread(target=work, daemon=True).start()
    return Response({'started': True, 'symbols': symbols}, status=status.HTTP_202_ACCEPTED)


@api_view(['GET'])
@permission_classes([IsPremium])
def strategy_metrics(request):
    qs = StrategyMetrics.objects.all()
    if request.query_params.get('symbol'):
        qs = qs.filter(symbol=request.query_params['symbol'].upper())
    return Response([{
        'id': m.id, 'symbol': m.symbol, 'strategy': m.strategy, 'output_signal': m.output_signal,
        'confidence': m.confidence, 'target_price': m.target_price, 'risk_rating': m.risk_rating,
        'signal_id': m.signal_id, 'created_at': m.created_at,
    } for m in qs[:100]])
