import React, { useState } from 'react'
import {
  Box,
  Typography,
  Chip,
  Collapse,
  Link,
  Alert,
  Divider,
  Tooltip,
} from '@mui/material'
import { Description, ExpandMore, ExpandLess } from '@mui/icons-material'

// Strategy outputs as a compact row of chips
export function StrategySummary({ strategies }) {
  if (!strategies) return null
  const chips = []
  const color = (v) =>
    /BUY|UP|STRONG_CANDIDATE|BULLISH/.test(v) ? 'success'
      : /SELL|DOWN|SHORT|BEARISH|AVOID/.test(v) ? 'error' : 'default'

  if (strategies.pivot) {
    const p = strategies.pivot
    chips.push({
      label: `Pivot: ${p.signal.replace('_', ' ')}`,
      color: color(p.signal),
      tip: `${p.description}. S1 ${p.pivot_points.support_1} · P ${p.pivot_points.pivot_point} · R1 ${p.pivot_points.resistance_1}`,
    })
  }
  if (strategies.next_day) {
    const n = strategies.next_day
    chips.push({ label: `Next day: ${n.prediction} ${n.confidence}%`, color: color(n.prediction), tip: n.recommendation })
  }
  if (strategies.screener) {
    const s = strategies.screener
    chips.push({ label: `Screener: ${s.recommendation.replace('_', ' ')}`, color: color(s.recommendation), tip: s.reasons.join(' · ') })
  }
  if (strategies.index_event && !strategies.index_event.error) {
    const e = strategies.index_event
    chips.push({
      label: `Index event: ${e.action}`,
      color: color(e.action),
      tip: `${e.rationale} Target ${e.target_price ?? '—'}, position ${e.position_size_pct}%`,
    })
  }
  if (strategies.volume?.ratio) {
    chips.push({ label: `Volume ${strategies.volume.ratio}× avg`, color: strategies.volume.ratio >= 2 ? 'warning' : 'default', tip: `20-day average ${strategies.volume.avg_20d.toLocaleString()}` })
  }

  return (
    <Box mb={1.5}>
      <Box display="flex" flexWrap="wrap" gap={1}>
        {chips.map((c) => (
          <Tooltip key={c.label} title={c.tip || ''}>
            <Chip size="small" label={c.label} color={c.color} variant="outlined" />
          </Tooltip>
        ))}
      </Box>
      {strategies.as_of && (
        <Typography variant="caption" color="text.disabled" display="block" mt={0.5}>
          Prices as of {strategies.as_of}
          {strategies.notes?.length ? ` · ${strategies.notes.join(' ')}` : ''}
        </Typography>
      )}
    </Box>
  )
}

function SourceItem({ source, open, onToggle }) {
  return (
    <Box id={`src-${source.ref}`} sx={{ py: 1 }}>
      <Box display="flex" alignItems="center" gap={1} sx={{ cursor: 'pointer' }} onClick={onToggle}>
        <Chip size="small" label={source.ref} color="primary" />
        <Typography variant="body2" sx={{ flex: 1 }}>
          {source.symbol} {source.doc_type}
          {source.filed_date ? ` · ${source.filed_date}` : ''}
          {source.section ? ` · ${source.section}` : ''}
        </Typography>
        <Typography variant="caption" color="text.disabled">
          {Math.round(source.similarity * 100)}% match
        </Typography>
        {open ? <ExpandLess fontSize="small" /> : <ExpandMore fontSize="small" />}
      </Box>
      <Collapse in={open}>
        <Typography variant="body2" sx={{ mt: 1, pl: 4, color: 'text.primary', opacity: 0.85, whiteSpace: 'pre-wrap' }}>
          {source.excerpt}
        </Typography>
        {source.url && (
          <Link href={source.url} target="_blank" rel="noreferrer" variant="caption" sx={{ pl: 4 }}>
            Open filing on SEC.gov
          </Link>
        )}
      </Collapse>
    </Box>
  )
}
// Turn the model's **bold** and "* " bullet lines into real formatting
const renderText = (text, keyBase) =>
  text
    .replace(/^\s*[*-]\s+/gm, '• ')
    .split(/(\*\*[^*]+\*\*)/g)
    .map((t, j) =>
      /^\*\*[^*]+\*\*$/.test(t)
        ? <strong key={`${keyBase}-${j}`}>{t.slice(2, -2)}</strong>
        : <React.Fragment key={`${keyBase}-${j}`}>{t}</React.Fragment>
    )

// Answer text with clickable [n] citations, then the cited sources
export default function RagAnswer({ result }) {
  const [openRef, setOpenRef] = useState(null)
  if (!result) return null

  const parts = result.answer.split(/(\[\d+\])/g)
  const jump = (ref) => {
    setOpenRef(ref)
    document.getElementById(`src-${ref}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }

  return (
    <Box>
      {!result.llm_used && (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          Local LLM unavailable, showing the most relevant filing passages instead.
        </Alert>
      )}
      <Typography variant="body1" component="div" sx={{ whiteSpace: 'pre-wrap', lineHeight: 1.6 }}>
        {parts.map((part, i) => {
          const m = part.match(/^\[(\d+)\]$/)
          if (!m) return <React.Fragment key={i}>{renderText(part, i)}</React.Fragment>
          const ref = Number(m[1])
          return (
            <Link key={i} component="button" onClick={() => jump(ref)} sx={{ verticalAlign: 'baseline', fontWeight: 600 }}>
              [{ref}]
            </Link>
          )
        })}
      </Typography>
      <Typography variant="caption" color="text.disabled" display="block" mt={1}>
        {result.llm_used ? `${result.model} · ${(result.latency_ms / 1000).toFixed(1)}s` : 'retrieval only'}
      </Typography>

      {result.sources?.length > 0 && (
        <>
          <Divider sx={{ my: 2 }} />
          <Box display="flex" alignItems="center" gap={1} mb={0.5}>
            <Description fontSize="small" color="primary" />
            <Typography variant="subtitle2">Sources from filings</Typography>
          </Box>
          {result.sources.map((s) => (
            <SourceItem
              key={s.chunk_id}
              source={s}
              open={openRef === s.ref}
              onToggle={() => setOpenRef(openRef === s.ref ? null : s.ref)}
            />
          ))}
        </>
      )}
    </Box>
  )
}
