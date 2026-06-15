import React, { useState, useEffect } from 'react'

export default function MongoStatusCard() {
  const [status, setStatus] = useState(null)
  const [stats, setStats] = useState(null)

  useEffect(() => {
    async function fetchStatus() {
      try {
        const res = await fetch('/mongo-status')
        const data = await res.json()
        setStatus(data)
        console.log('[MONGO_STATUS]', JSON.stringify(data))
      } catch (e) {
        setStatus({ connected: false })
      }
    }

    async function fetchStats() {
      try {
        const res = await fetch('/mongo-stats')
        const data = await res.json()
        setStats(data)
        console.log('[MONGO_STATS]', JSON.stringify(data))
      } catch (e) {
        setStats({ parliament_records: 0, pdf_chunks: 0, indexed_pdfs: 0 })
      }
    }

    fetchStatus()
    fetchStats()
  }, [])

  const isConnected = status?.connected === true

  return (
    <div style={{
      display: 'flex',
      alignItems: 'center',
      gap: '8px',
      padding: '6px 10px',
      borderRadius: '6px',
      background: 'var(--surface2)',
      border: '1px solid var(--border)',
      fontSize: '11px',
      fontFamily: 'var(--mono)',
    }}>
      <span style={{
        width: '6px',
        height: '6px',
        borderRadius: '50%',
        background: isConnected ? 'var(--green)' : 'var(--red)',
      }} />
      <span style={{ color: 'var(--text2)', fontWeight: 500 }}>
        DB
      </span>
      {stats && (
        <span style={{ color: 'var(--text3)' }}>
          {stats.parliament_records ?? 0}/
          {stats.pdf_chunks ?? 0}/
          {stats.indexed_pdfs ?? 0}
        </span>
      )}
    </div>
  )
}