import React from 'react'

const dotBase = {
  width: '5px',
  height: '5px',
  borderRadius: '50%',
  background: 'var(--accent2)',
  display: 'inline-block',
}

export default function ThinkingBubble({ text }) {
  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'flex-start',
      gap: '6px',
      animation: 'fadeUp 0.25s ease both',
    }}>
      <span style={{
        fontFamily: 'var(--mono)',
        fontSize: '11px',
        color: 'var(--text3)',
        letterSpacing: '0.5px',
        paddingLeft: '4px',
      }}>
        agent
      </span>

      <div style={{
        display: 'flex',
        alignItems: 'center',
        gap: '10px',
        padding: '12px 16px',
        background: 'var(--surface2)',
        border: '1px solid var(--border)',
        borderRadius: '14px',
        borderBottomLeftRadius: '4px',
        fontFamily: 'var(--mono)',
        fontSize: '13px',
        color: 'var(--text2)',
      }}>
        {/* Dots */}
        <div style={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
          {[0, 1, 2].map(i => (
            <span
              key={i}
              style={{
                ...dotBase,
                animation: `pulse 1.2s infinite ${i * 0.2}s`,
              }}
            />
          ))}
        </div>
        <span>{text}</span>
      </div>
    </div>
  )
}