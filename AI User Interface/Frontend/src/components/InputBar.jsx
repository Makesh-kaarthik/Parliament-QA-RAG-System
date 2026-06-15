import React, { useState, useRef, useEffect } from 'react'
import { Send, Square } from 'lucide-react'
import ModelSelector from './ModelSelector'

export default function InputBar({

  onSend,
  onCancel,
  loading,
  prefill,
  onPrefillConsumed,
  models,
  selectedModel,
  onModelChange,
}) {

  const [value, setValue] = useState('')
  const textareaRef = useRef(null)

  // ── Handle prefill ────────────────────────────────────────
  useEffect(() => {
    if (prefill) {
      setValue(prefill)
      onPrefillConsumed()
      textareaRef.current?.focus()
    }
  }, [prefill, onPrefillConsumed])

  // ── Auto-resize textarea ──────────────────────────────────
  useEffect(() => {
    const ta = textareaRef.current
    if (!ta) return
    ta.style.height = 'auto'
    ta.style.height = Math.min(ta.scrollHeight, 120) + 'px'
  }, [value])

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      // Escape hatch — Escape key cancels mid-stream
      handleSend()
    }
    if (e.key === 'Escape' && loading) {
      onCancel?.()
    }
  }

  const handleSend = () => {
    const q = value.trim()
    if (!q || loading) return
    onSend(q)
    setValue('')
    if (textareaRef.current) textareaRef.current.style.height = 'auto'
  }

  // ── Whether the send button should pulse green ────────────
  const canSend = value.trim() && !loading

  return (
    <div style={{
      borderTop: '1px solid var(--border)',
      padding: '12px 24px 20px',
      flexShrink: 0,
      background: 'var(--bg)',
    }}>

      {/* ── Toolbar row ── */}
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '10px',
          marginBottom: '10px',
          flexWrap: 'wrap',
        }}
      >
        <span
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '6px',
            fontFamily: 'var(--mono)',
            fontSize: '12px',
            padding: '4px 10px',
            borderRadius: '20px',
            border: '1px solid rgba(34,197,94,0.3)',
            background: 'rgba(34,197,94,0.10)',
            color: '#22c55e',
            fontWeight: 600,
            userSelect: 'none',
          }}
        >
          ⬡ Parliament
        </span>

        <span
          style={{
            color: 'var(--border2)',
            fontSize: '16px',
            lineHeight: 1,
          }}
        >
          |
        </span>

        <ModelSelector
          models={models}
          selectedModel={selectedModel}
          onChange={onModelChange}
        />


        {loading && (
          <span
            style={{
              marginLeft: 'auto',
              display: 'flex',
              alignItems: 'center',
              gap: '6px',
              fontFamily: 'var(--mono)',
              fontSize: '11px',
              color: '#22c55e',
              animation: 'fadeUp 0.2s ease both',
            }}
          >
            {[0, 1, 2].map(i => (
              <span
                key={i}
                style={{
                  width: '4px',
                  height: '4px',
                  borderRadius: '50%',
                  background: '#22c55e',
                  animation: `thinkingPulse 1.2s ease-in-out ${i * 0.2}s infinite`,
                }}
              />
            ))}
            generating
          </span>
        )}
      </div>

      {/* ── Input row ── */}
      <div style={{
        display: 'flex', alignItems: 'flex-end', gap: '10px',
        background: 'var(--surface)',
        border: `1px solid ${loading ? 'rgba(34,197,94,0.35)' :
          value ? 'rgba(34,197,94,0.4)' :
            'var(--border2)'
          }`,
        borderRadius: '14px',
        padding: '10px 10px 10px 16px',
        transition: 'border-color 0.2s',
      }}>
        <textarea
          ref={textareaRef}
          value={value}
          onChange={e => setValue(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={loading}
          placeholder={loading
            ? 'Generating response...'
            : 'Ask a Lok Sabha parliament question...'
          }
          rows={1}
          style={{
            flex: 1, background: 'none', border: 'none', outline: 'none',
            fontFamily: 'var(--font)', fontSize: '14px',
            color: loading ? 'var(--text3)' : 'var(--text)',
            resize: 'none', minHeight: '22px', maxHeight: '120px',
            lineHeight: 1.5, padding: '2px 0',
            transition: 'color 0.2s',
          }}
        />

        {/* ── Send / Stop button ── */}
        {loading ? (
          // Stop button — shown while streaming
          <button
            onClick={() => onCancel?.()}
            title="Stop generating (Esc)"
            style={{
              width: '36px', height: '36px', borderRadius: '10px',
              background: 'rgba(239,68,68,0.12)',
              border: '1px solid rgba(239,68,68,0.35)',
              cursor: 'pointer',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              flexShrink: 0,
              transition: 'all 0.15s',
              animation: 'fadeUp 0.15s ease both',
            }}
            onMouseEnter={e => e.currentTarget.style.background = 'rgba(239,68,68,0.22)'}
            onMouseLeave={e => e.currentTarget.style.background = 'rgba(239,68,68,0.12)'}
          >
            <Square size={13} color="#ef4444" fill="#ef4444" />
          </button>
        ) : (
          // Send button — shown when idle
          <button
            onClick={handleSend}
            disabled={!canSend}
            style={{
              width: '36px', height: '36px', borderRadius: '10px',
              background: canSend ? 'rgba(34,197,94,0.15)' : 'var(--surface3)',
              border: `1px solid ${canSend ? 'rgba(34,197,94,0.3)' : 'transparent'}`,
              cursor: canSend ? 'pointer' : 'not-allowed',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              flexShrink: 0,
              opacity: canSend ? 1 : 0.4,
              transition: 'all 0.15s',
            }}
          >
            <Send size={15} color={canSend ? '#22c55e' : 'var(--text3)'} />
          </button>
        )}
      </div>

      {/* ── Hint row ── */}
      <div style={{
        fontFamily: 'var(--mono)', fontSize: '11px', color: 'var(--text3)',
        textAlign: 'center', marginTop: '8px', letterSpacing: '0.3px',
      }}>
        {loading ? (
          // Swap hint text while streaming
          <>
            <kbd style={kbdStyle}>Esc</kbd> to stop generation
          </>
        ) : (
          <>
            <kbd style={kbdStyle}>Enter</kbd> to send ·{' '}
            <kbd style={kbdStyle}>Shift+Enter</kbd> for new line
          </>
        )}
      </div>
    </div>
  )
}

const kbdStyle = {
  fontFamily: 'var(--mono)',
  background: 'var(--surface2)',
  border: '1px solid var(--border2)',
  borderRadius: '4px',
  padding: '1px 5px',
  fontSize: '10px',
}