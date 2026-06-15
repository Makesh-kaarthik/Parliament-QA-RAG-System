import React from 'react'
import { Landmark } from 'lucide-react'
import { PIPELINE_STEPS } from '../hooks/useChat'



const styles = {
  sidebar: {
    width: '260px',
    background: 'var(--surface)',
    borderRight: '1px solid var(--border)',
    display: 'flex',
    flexDirection: 'column',
    flexShrink: 0,
    overflow: 'hidden',
  },
  logo: {
    padding: '24px 20px 20px',
    borderBottom: '1px solid var(--border)',
  },
  logoMark: {
    display: 'flex',
    alignItems: 'center',
    gap: '10px',
  },
  logoIcon: {
    width: '32px',
    height: '32px',
    background: '#22c55e',
    borderRadius: '8px',
    display: 'flex',
    alignItems: 'center',
    justifyContent: 'center',
  },
  logoText: {
    fontSize: '15px',
    fontWeight: 700,
    letterSpacing: '-0.3px',
    color: 'var(--text)',
  },
  logoSub: {
    fontFamily: 'var(--mono)',
    fontSize: '10px',
    color: 'var(--text3)',
    textTransform: 'uppercase',
    letterSpacing: '0.5px',
    marginTop: '2px',
  },
  section: {
    padding: '16px 12px 8px',
    flex: 1,
  },
  sectionLabel: {
    fontFamily: 'var(--mono)',
    fontSize: '10px',
    textTransform: 'uppercase',
    letterSpacing: '1px',
    color: 'var(--text3)',
    padding: '0 8px',
    marginBottom: '10px',
  },
  statusBar: {
    padding: '12px',
    borderTop: '1px solid var(--border)',
  },
  apiBadge: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    padding: '8px 10px',
    background: 'var(--surface2)',
    borderRadius: '8px',
    fontFamily: 'var(--mono)',
    fontSize: '12px',
    color: 'var(--text2)',
  },
  apiDot: {
    width: '6px',
    height: '6px',
    borderRadius: '50%',
    background: 'var(--green)',
    boxShadow: '0 0 6px rgba(61,201,138,0.5)',
    flexShrink: 0,
  },
}

function PipelineStep({ step, isActive, isDone }) {
  const dotStyle = {
    width: '6px',
    height: '6px',
    borderRadius: '50%',
    flexShrink: 0,
    transition: 'background 0.3s, box-shadow 0.3s',
    background: isDone
      ? 'var(--green)'
      : isActive
        ? '#22c55e'
        : 'var(--text3)',
    boxShadow: isActive ? '0 0 6px rgba(34,197,94,0.5)' : 'none',
  }

  const rowStyle = {
    display: 'flex',
    alignItems: 'center',
    gap: '10px',
    padding: '8px',
    borderRadius: '8px',
    fontSize: '13px',
    color: isActive ? 'var(--text)' : isDone ? 'var(--text2)' : 'var(--text3)',
    transition: 'color 0.3s',
  }

  return (
    <div style={rowStyle}>
      <div style={dotStyle} />
      <span>{step.label}</span>
    </div>
  )
}

export default function Sidebar({ activeStep, doneSteps, pdfCount }) {
  // ISSUE 5: Use passed pdfCount instead of hardcoded value
  const displayCount = pdfCount !== undefined ? pdfCount.toLocaleString() : '—'
  return (
    <aside style={styles.sidebar}>


      {/* Logo */}
      <div style={styles.logo}>
        <div style={styles.logoMark}>
          <div style={styles.logoIcon}>
            <Landmark size={16} color="white" />
          </div>
          <div>
            <div style={styles.logoText}>Sansad AI</div>
            <div style={styles.logoSub}>Lok Sabha Q&amp;A</div>
          </div>
        </div>
      </div>



      {/* Pipeline */}
      <div style={styles.section}>
        <div style={styles.sectionLabel}>Retrieval Pipeline</div>
        {PIPELINE_STEPS.map(step => (

          <PipelineStep
            key={step.id}
            step={step}
            isActive={activeStep === step.id}
            isDone={doneSteps.includes(step.id)}
          />
        ))}
      </div>

      {/* Status */}
      {/*Change only the statusBar section at the bottom:*/}

      {/* Status */}
      <div style={styles.statusBar}>
        <div style={styles.apiBadge}>
          <div style={styles.apiDot} />
          <span>Connected · Budget Session 2026</span>
        </div>
        {/* NEW — dataset size indicator */}
        <div style={{
          marginTop: '8px',
          display: 'flex', justifyContent: 'space-between',
          padding: '0 2px',
          fontFamily: 'var(--mono)', fontSize: '10px', color: 'var(--text3)',
        }}>
          <span>{displayCount} PDFs indexed</span>
          <span>BM25 + Groq</span>
        </div>
      </div>

    </aside>
  )
}