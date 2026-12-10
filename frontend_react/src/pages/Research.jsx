import React, { useEffect, useState } from 'react'
import {
  Box,
  Typography,
  Paper,
  Grid,
  TextField,
  Button,
  Chip,
  Alert,
  CircularProgress,
  Table,
  TableHead,
  TableRow,
  TableCell,
  TableBody,
  Link,
} from '@mui/material'
import { Search, CloudDownload, Refresh } from '@mui/icons-material'
import { toast } from 'react-toastify'
import { ragAPI, isPremium, isSystemAdmin } from '../services/api'
import { useAuth } from '../contexts/AuthContext'
import RagAnswer, { StrategySummary } from '../components/RagAnswer'

function StatusBar({ status }) {
  if (!status) return null
  const o = status.ollama
  return (
    <Box display="flex" flexWrap="wrap" gap={1} mb={3}>
      <Chip label={`${status.documents} documents · ${status.chunks} chunks`} variant="outlined" />
      <Chip label={`Embeddings: ${status.embedding_model.split('/').pop()}`} variant="outlined" />
      <Chip
        label={o.reachable ? (o.model_pulled ? `LLM: ${o.model} ready` : `LLM: run "ollama pull ${o.model}"`) : 'LLM: Ollama not running'}
        color={o.reachable && o.model_pulled ? 'success' : 'warning'}
        variant="outlined"
      />
    </Box>
  )
}

export default function Research() {
  const { user } = useAuth()
  const [status, setStatus] = useState(null)
  const [docs, setDocs] = useState([])
  const [symbol, setSymbol] = useState('')
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState(null)
  const [asking, setAsking] = useState(false)
  const [ingestSymbols, setIngestSymbols] = useState('')

  const load = async () => {
    try {
      const s = await ragAPI.status()
      setStatus(s.data)
      if (s.data.can_use_rag) setDocs((await ragAPI.documents()).data)
    } catch (err) {
      toast.error('Could not load research status')
    }
  }

  useEffect(() => { load() }, [])

  // Poll while an admin ingestion job runs
  useEffect(() => {
    if (!status?.ingest_job?.running) return
    const t = setTimeout(load, 4000)
    return () => clearTimeout(t)
  }, [status])

  const ask = async (e) => {
    e.preventDefault()
    if (!question.trim()) return
    setAsking(true)
    setResult(null)
    try {
      const res = await ragAPI.ask({ question, symbol: symbol.trim() || undefined })
      setResult(res.data)
    } catch (err) {
      toast.error(err.response?.data?.detail || err.response?.data?.error || 'Question failed')
    } finally {
      setAsking(false)
    }
  }

  const ingest = async () => {
    const symbols = ingestSymbols.split(/[\s,]+/).filter(Boolean)
    if (!symbols.length) return
    try {
      await ragAPI.ingest({ symbols })
      toast.success(`Ingesting filings for ${symbols.join(', ')}`)
      setIngestSymbols('')
      setTimeout(load, 1500)
    } catch (err) {
      toast.error(err.response?.data?.detail || err.response?.data?.error || 'Could not start ingestion')
    }
  }

  if (user && !isPremium(user)) {
    return (
      <Box>
        <Typography variant="h4" gutterBottom>Filing Research</Typography>
        <Alert severity="info">
          Filing research and the local AI assistant are for Premium Quant Analyst accounts. Ask a System Admin to
          upgrade your role.
        </Alert>
      </Box>
    )
  }

  const job = status?.ingest_job

  return (
    <Box>
      <Box display="flex" justifyContent="space-between" alignItems="center" mb={2}>
        <Typography variant="h4">Filing Research</Typography>
        <Button startIcon={<Refresh />} variant="outlined" onClick={load}>Refresh</Button>
      </Box>
      <StatusBar status={status} />

      <Grid container spacing={3}>
        <Grid item xs={12} lg={7}>
          <Paper sx={{ p: 3 }}>
            <Box component="form" onSubmit={ask} display="flex" gap={2} flexWrap="wrap" mb={2}>
              <TextField
                label="Ticker (optional)"
                size="small"
                value={symbol}
                onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                sx={{ width: 140 }}
              />
              <TextField
                label="Question"
                size="small"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="What supply-chain risks does the latest 10-K describe?"
                sx={{ flex: 1, minWidth: 240 }}
              />
              <Button type="submit" variant="contained" startIcon={<Search />} disabled={asking}>Ask</Button>
            </Box>
            {asking && (
              <Box display="flex" alignItems="center" gap={2} py={3}>
                <CircularProgress size={22} />
                <Typography variant="body2" color="text.secondary">Searching filings and asking the local model…</Typography>
              </Box>
            )}
            {result && (
              <>
                <StrategySummary strategies={result.strategies} />
                <RagAnswer result={result} />
              </>
            )}
            {!asking && !result && (
              <Typography variant="body2" color="text.secondary">
                Answers come only from ingested filings and cite them. Add a ticker to search one company and see its
                strategy signals.
              </Typography>
            )}
          </Paper>
        </Grid>

        <Grid item xs={12} lg={5}>
          {isSystemAdmin(user) && (
            <Paper sx={{ p: 3, mb: 3 }}>
              <Typography variant="h6" gutterBottom>Ingest SEC filings</Typography>
              <Box display="flex" gap={1}>
                <TextField
                  size="small"
                  fullWidth
                  placeholder="AAPL, NVDA, PLTR"
                  value={ingestSymbols}
                  onChange={(e) => setIngestSymbols(e.target.value.toUpperCase())}
                  disabled={job?.running}
                />
                <Button variant="contained" startIcon={<CloudDownload />} onClick={ingest} disabled={job?.running}>
                  Ingest
                </Button>
              </Box>
              {job?.running && <Alert severity="info" sx={{ mt: 2 }}>Ingesting {job.last?.symbols?.join(', ')}…</Alert>}
              {!job?.running && job?.last && (
                <Alert severity={job.last.errors?.length ? 'warning' : 'success'} sx={{ mt: 2 }}>
                  Last run: {job.last.documents ?? 0} filings, {job.last.chunks ?? 0} chunks
                  {job.last.errors?.length ? ` · ${job.last.errors.join('; ')}` : ''}
                </Alert>
              )}
            </Paper>
          )}

          <Paper sx={{ p: 3 }}>
            <Typography variant="h6" gutterBottom>Documents ({docs.length})</Typography>
            {docs.length === 0 ? (
              <Typography variant="body2" color="text.secondary">
                Nothing ingested yet. Run <code>python manage.py ingest_filings --symbols AAPL</code>.
              </Typography>
            ) : (
              <Box sx={{ maxHeight: 480, overflow: 'auto' }}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell>Ticker</TableCell>
                      <TableCell>Type</TableCell>
                      <TableCell>Filed</TableCell>
                      <TableCell align="right">Chunks</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {docs.map((d) => (
                      <TableRow key={d.id} hover>
                        <TableCell>{d.symbol}</TableCell>
                        <TableCell>
                          {d.url ? <Link href={d.url} target="_blank" rel="noreferrer">{d.doc_type}</Link> : d.doc_type}
                        </TableCell>
                        <TableCell>{d.filed_date || '—'}</TableCell>
                        <TableCell align="right">{d.chunks}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </Box>
            )}
          </Paper>
        </Grid>
      </Grid>
    </Box>
  )
}
