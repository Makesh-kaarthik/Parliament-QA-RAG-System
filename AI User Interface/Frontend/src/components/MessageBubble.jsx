import React, { useState } from 'react'
import { RefreshCw, Cpu, FileText, ChevronDown } from 'lucide-react'

// ── Blinking cursor shown while tokens stream in ──────────
function StreamCursor() {
  return (
    <span style={{
      display: 'inline-block',
      width: '2px',
      height: '0.85em',
      background: 'var(--accent2)',
      marginLeft: '3px',
      verticalAlign: 'middle',
      borderRadius: '1px',
      animation: 'cursorBlink 0.75s step-end infinite',
    }} />
  )
}

// ── Thinking dots shown before first token arrives ────────
function ThinkingDots() {
  return (
    <span style={{
      display: 'inline-flex',
      alignItems: 'center',
      gap: '4px',
      padding: '2px 0',
    }}>
      {[0, 1, 2].map(i => (
        <span key={i} style={{
          width: '6px',
          height: '6px',
          borderRadius: '50%',
          background: 'var(--accent2)',
          opacity: 0.4,
          animation: `thinkingPulse 1.2s ease-in-out ${i * 0.2}s infinite`,
        }} />
      ))}
    </span>
  )
}

// ── Query pill (unchanged) ────────────────────────────────
function QueryPill({ query }) {
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: '5px',
      fontFamily: 'var(--mono)', fontSize: '11px',
      padding: '3px 10px', borderRadius: '20px',
      background: 'var(--accent-dim)',
      border: '1px solid rgba(124,106,245,0.2)', color: 'var(--accent2)',
    }}>
      <RefreshCw size={10} />
      {query}
    </span>
  )
}

// ── Model pill (unchanged) ────────────────────────────────
function ModelPill({ model }) {
  const MODEL_NAMES = {
    'llama-3.3-70b-versatile':                   'Llama 3.3 70B',
    'llama-3.1-8b-instant':                      'Llama 3.1 8B (Fast)',
    'meta-llama/llama-4-scout-17b-16e-instruct':  'Llama 4 Scout 17B',
    'openai/gpt-oss-120b':                        'GPT OSS 120B',
    'openai/gpt-oss-20b':                         'GPT OSS 20B (Fastest)',
    'qwen/qwen3-32b':                             'Qwen3 32B',
  };

  const label = MODEL_NAMES[model] || model;



  return (
    <span
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '5px',
        fontFamily: 'var(--mono)',
        fontSize: '11px',
        padding: '3px 10px',
        borderRadius: '20px',
        background: 'var(--surface2)',
        border: '1px solid var(--border)',
        color: 'var(--text3)',
      }}
    >
      <Cpu size={10} />
      {label}
    </span>
  )
}

// ── Streaming status pill ─────────────────────────────────
function StreamingPill() {
  return (
    <span style={{
      display: 'inline-flex', alignItems: 'center', gap: '5px',
      fontFamily: 'var(--mono)', fontSize: '11px',
      padding: '3px 10px', borderRadius: '20px',
      background: 'rgba(34,197,94,0.08)',
      border: '1px solid rgba(34,197,94,0.25)',
      color: '#22c55e',
    }}>
      <span style={{
        width: '5px', height: '5px', borderRadius: '50%',
        background: '#22c55e',
        animation: 'thinkingPulse 1s ease-in-out infinite',
        flexShrink: 0,
      }} />
      streaming
    </span>
  )
}

// ── Sources section (collapsible, streaming-aware) ────────
function SourcesSection({ sources, isStreaming }) {
  const [open, setOpen] = useState(false)
  if (!sources || sources.length === 0) return null

  return (
    <div style={{ width: '100%', maxWidth: '70%' }}>

      <button
        onClick={() => setOpen(o => !o)}
        style={{
          display: 'inline-flex', alignItems: 'center', gap: '6px',
          fontFamily: 'var(--mono)', fontSize: '11px',
          padding: '3px 10px', borderRadius: '20px',
          background: 'var(--green-dim)',
          border: '1px solid rgba(61,201,138,0.2)',
          color: 'var(--green)',
          cursor: 'pointer',
          transition: 'all 0.15s',
        }}
      >
        <FileText size={10} />
        {sources.length} parliament source{sources.length > 1 ? 's' : ''}
        {/* Subtle pulse on the toggle while still streaming */}
        {isStreaming && (
          <span style={{
            width: '5px', height: '5px', borderRadius: '50%',
            background: 'var(--green)',
            animation: 'thinkingPulse 1s ease-in-out infinite',
          }} />
        )}
        <ChevronDown size={10} style={{
          transform: open ? 'rotate(180deg)' : 'rotate(0deg)',
          transition: 'transform 0.2s',
        }} />
      </button>

      {open && (
        <div style={{
          marginTop: '8px',
          display: 'flex', flexDirection: 'column', gap: '6px',
          animation: 'fadeUp 0.2s ease both',
        }}>
          {sources.map((s, i) => (
            <div key={i} style={{
              padding: '10px 14px',
              background: 'var(--surface)',
              border: '1px solid var(--border)',
              borderRadius: '10px',
              fontSize: '12px',
              lineHeight: 1.6,
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                <span style={{ fontFamily: 'var(--mono)', color: 'var(--accent2)', fontSize: '11px' }}>
                  Q.{s.q_no}
                </span>
                <span style={{ fontFamily: 'var(--mono)', color: 'var(--text3)', fontSize: '10px' }}>
                  score {Number(s.score).toFixed(2)}
                </span>
              </div>
              <div style={{ color: 'var(--text)', fontWeight: 600, marginBottom: '2px' }}>
                {s.subject}
              </div>
              <div style={{ display: 'flex', gap: '12px' }}>
                <span style={{ fontFamily: 'var(--mono)', color: 'var(--text3)', fontSize: '11px' }}>
                  {s.ministry}
                </span>
                <span style={{ fontFamily: 'var(--mono)', color: 'var(--text3)', fontSize: '11px' }}>
                  {s.date}
                </span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

// ── Main component ────────────────────────────────────────
export default function MessageBubble({ message }) {
  const isUser = message.role === 'user'

  const content = message.content ?? message.text ?? ''

  const isThinking =
    !isUser &&
    message.thinking &&
    !content

  const isStreaming =
    !isUser &&
    message.streaming === true

  return (
    <div style={{
      display: 'flex', flexDirection: 'column',
      alignItems: isUser ? 'flex-end' : 'flex-start',
      gap: '6px',
      animation: 'fadeUp 0.25s ease both',
    }}>

      {/* ── Label row ── */}
      <span style={{
        fontFamily: 'var(--mono)', fontSize: '11px', color: 'var(--text3)',
        letterSpacing: '0.5px',
        paddingLeft: isUser ? 0 : '4px',
        paddingRight: isUser ? '4px' : 0,
      }}>
        {isUser ? 'you' : 'agent'}
      </span>

      {/* ── Bubble ── */}
      <div style={{
        maxWidth: '70%', padding: '14px 18px', borderRadius: '14px',
        borderBottomRightRadius: isUser ? '4px' : '14px',
        borderBottomLeftRadius: isUser ? '14px' : '4px',
        fontSize: '14px', lineHeight: 1.7,
        background: isUser ? 'var(--accent)' : 'var(--surface2)',
        border: isUser ? 'none' : '1px solid var(--border)',
        color: isUser ? 'white' : 'var(--text)',
        whiteSpace: 'pre-wrap',
        // Subtle shimmer on the bubble border while streaming
        boxShadow: isStreaming
          ? '0 0 0 1px rgba(34,197,94,0.25)'
          : 'none',
        transition: 'box-shadow 0.3s',
      }}>
        {/* Thinking dots — before first token */}
        {isThinking
          ? <ThinkingDots />
          : (
            <>
              {content}
              {/* Cursor — while streaming and content exists */}
              {isStreaming && content && <StreamCursor />}
            </>
          )
        }
      </div>

      {/* ── Meta pills — agent only ── */}
      {!isUser && (
        <div
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '6px',
            paddingLeft: '4px',
          }}
        >
          {isStreaming && <StreamingPill />}

          {message.optimizedQuery && (
            <QueryPill query={message.optimizedQuery} />
          )}

          {message.model && (
            <ModelPill model={message.model} />
          )}
        </div>
      )}

      {/* ── Sources — agent only ── */}
      {!isUser && (
        <div style={{ paddingLeft: '4px' }}>
          <SourcesSection sources={message.sources} isStreaming={isStreaming} />
        </div>
      )}

    </div>
  )
}