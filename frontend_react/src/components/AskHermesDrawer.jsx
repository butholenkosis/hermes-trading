import React, { useEffect, useRef, useState } from 'react'
import {
  Drawer,
  Box,
  Typography,
  IconButton,
  TextField,
  Button,
  CircularProgress,
  Divider,
  Chip,
  Alert,
} from '@mui/material'
import { Close, Send, AutoAwesome } from '@mui/icons-material'
import { ragAPI } from '../services/api'
import RagAnswer, { StrategySummary } from './RagAnswer'

// Side panel opened from a Signal card: runs the signal brief, then takes follow-up questions
export default function AskHermesDrawer({ signal, open, onClose }) {
  const [turns, setTurns] = useState([]) // [{question, result, error}]
  const [loading, setLoading] = useState(false)
  const [question, setQuestion] = useState('')
  const bottomRef = useRef(null)

  useEffect(() => {
    if (!open || !signal) return
    setTurns([])
    setQuestion('')
    run(() => ragAPI.signalBrief(signal.id), 'Signal brief')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, signal?.id])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [turns, loading])

  const run = async (call, label) => {
    setLoading(true)
    try {
      const res = await call()
      setTurns((t) => [...t, { question: label, result: res.data }])
    } catch (err) {
      const msg = err.response?.data?.detail || err.response?.data?.error || err.message
      setTurns((t) => [...t, { question: label, error: msg }])
    } finally {
      setLoading(false)
    }
  }

  const askFollowUp = (e) => {
    e.preventDefault()
    const q = question.trim()
    if (!q || loading) return
    setQuestion('')
    run(() => ragAPI.ask({ question: q, symbol: signal.stock, signal_id: signal.id }), q)
  }

  return (
    <Drawer anchor="right" open={open} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', sm: 560 } } }}>
      <Box display="flex" flexDirection="column" height="100%">
        <Box p={2} display="flex" alignItems="flex-start" gap={1}>
          <AutoAwesome color="primary" sx={{ mt: 0.5 }} />
          <Box flex={1}>
            <Typography variant="h6">Ask Hermes · {signal?.stock}</Typography>
            <Typography variant="body2" color="text.secondary">{signal?.title}</Typography>
            {signal?.index_name && <Chip size="small" label={signal.index_name} variant="outlined" sx={{ mt: 1 }} />}
          </Box>
          <IconButton onClick={onClose}><Close /></IconButton>
        </Box>
        <Divider />

        <Box flex={1} overflow="auto" p={2}>
          {turns.map((t, i) => (
            <Box key={i} mb={3}>
              <Typography variant="overline" color="primary">{t.question}</Typography>
              {t.error ? (
                <Alert severity="error">{t.error}</Alert>
              ) : (
                <>
                  <StrategySummary strategies={t.result.strategies} />
                  <RagAnswer result={t.result} />
                </>
              )}
            </Box>
          ))}
          {loading && (
            <Box display="flex" alignItems="center" gap={2} py={2}>
              <CircularProgress size={22} />
              <Typography variant="body2" color="text.secondary">
                Running strategies, searching filings and asking the local model…
              </Typography>
            </Box>
          )}
          <div ref={bottomRef} />
        </Box>

        <Divider />
        <Box component="form" onSubmit={askFollowUp} p={2} display="flex" gap={1}>
          <TextField
            fullWidth
            size="small"
            placeholder={`Ask about ${signal?.stock || 'this stock'}'s filings…`}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={loading}
          />
          <Button type="submit" variant="contained" disabled={loading || !question.trim()}>
            <Send fontSize="small" />
          </Button>
        </Box>
      </Box>
    </Drawer>
  )
}
