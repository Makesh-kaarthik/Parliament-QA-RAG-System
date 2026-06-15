import React, { useEffect, useRef } from 'react'
import { Landmark } from 'lucide-react'
import MessageBubble from './MessageBubble'
import ThinkingBubble from './ThinkingBubble'

const SUGGESTIONS = [
  'How many MSMEs are registered in Maharashtra?',
  'What is the status of the Delhi-Meerut RRTS corridor?',
  'What steps has the government taken to reduce crude oil imports?',
  'How has the government protected LPG consumers from rising prices?',
]

function EmptyState({ onSuggest }) {
  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      flex: 1,
      gap: '16px',
      textAlign: 'center',
      padding: '60px 40px',
    }}>
      <div style={{
        width: '56px',
        height: '56px',
        background: 'rgba(34,197,94,0.1)',
        border: '1px solid rgba(34,197,94,0.2)',
        borderRadius: '16px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
      }}>
        <Landmark size={24} color="#22c55e" strokeWidth={1.5} />
      </div>

      <div>
        <div style={{ fontSize: '20px', fontWeight: 700, color: 'var(--text)', marginBottom: '8px' }}>
          Ask Parliament
        </div>
        <div style={{ fontSize: '14px', color: 'var(--text2)', maxWidth: '360px', lineHeight: 1.7 }}>
          Search official Lok Sabha Q&amp;A records from Budget Session 2026, sourced directly from sansad.in.
        </div>
      </div>

      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', justifyContent: 'center', marginTop: '8px' }}>
        {SUGGESTIONS.map(s => (
          <button
            key={s}
            onClick={() => onSuggest(s)}
            style={{
              fontFamily: 'var(--font)',
              fontSize: '13px',
              padding: '8px 16px',
              background: 'var(--surface2)',
              border: '1px solid var(--border2)',
              borderRadius: '20px',
              color: 'var(--text2)',
              cursor: 'pointer',
              transition: 'all 0.15s',
            }}
            onMouseEnter={e => {
              e.target.style.background = 'var(--surface3)'
              e.target.style.color = 'var(--text)'
              e.target.style.borderColor = 'rgba(34,197,94,0.4)'
            }}
            onMouseLeave={e => {
              e.target.style.background = 'var(--surface2)'
              e.target.style.color = 'var(--text2)'
              e.target.style.borderColor = 'var(--border2)'
            }}
          >
            {s}
          </button>
        ))}
      </div>
    </div>
  )
}

export default function ChatWindow({ messages, loading, thinkingText, onSuggest }) {
  const bottomRef = useRef(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  return (
    <div style={{
      flex: 1,
      overflowY: 'auto',
      padding: '32px 40px',
      display: 'flex',
      flexDirection: 'column',
      gap: '28px',
    }}>
      {messages.length === 0 && !loading ? (
        <EmptyState onSuggest={onSuggest} />
      ) : (
        <>
          {messages.map(msg => (
            <MessageBubble key={msg.id} message={msg} />
          ))}
          {loading && <ThinkingBubble text={thinkingText} />}
          <div ref={bottomRef} />
        </>
      )}
    </div>
  )
}