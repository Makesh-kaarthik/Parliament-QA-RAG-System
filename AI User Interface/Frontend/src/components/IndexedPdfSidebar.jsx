import React, { useEffect, useMemo, useState } from 'react'

const styles = {
  sidebar: {
    width: '320px',
    flexShrink: 0,
    borderLeft: '1px solid var(--border)',
    height: '100%',
    display: 'flex',
    flexDirection: 'column',
    background: 'var(--surface)',
    overflow: 'hidden',
  },
  header: {
    position: 'sticky',
    top: 0,
    zIndex: 5,
    background: 'var(--surface)',
    borderBottom: '1px solid var(--border)',
    padding: '14px 16px',
  },
  headerTitle: {
    fontSize: '14px',
    fontWeight: 700,
    color: 'var(--text)',
    marginBottom: '4px',
  },
  headerMeta: {
    fontFamily: 'var(--mono)',
    fontSize: '11px',
    color: 'var(--text3)',
  },
  searchWrap: {
    marginTop: '10px',
  },
  searchInput: {
    width: '100%',
    padding: '10px 12px',
    borderRadius: '10px',
    border: '1px solid var(--border2)',
    background: 'var(--surface2)',
    color: 'var(--text)',
    outline: 'none',
    fontFamily: 'var(--mono)',
    fontSize: '12px',
  },
  list: {
    overflowY: 'auto',
    padding: '12px 12px 16px',
  },
  state: {
    padding: '18px 8px',
    fontFamily: 'var(--mono)',
    fontSize: '12px',
    color: 'var(--text2)',
  },
  errorBox: {
    padding: '12px',
    marginBottom: '12px',
    borderRadius: '10px',
    border: '1px solid rgba(239, 68, 68, 0.3)',
    background: 'rgba(239, 68, 68, 0.08)',
    fontFamily: 'var(--mono)',
    fontSize: '11px',
    color: '#ef4444',
  },
  errorTitle: {
    fontWeight: 700,
    marginBottom: '6px',
    color: '#dc2626',
  },
  errorDetails: {
    fontSize: '10px',
    lineHeight: '1.4',
    marginBottom: '6px',
    color: '#b91c1c',
    wordBreak: 'break-word',
  },
  retryBtn: {
    width: '100%',
    padding: '8px 12px',
    marginTop: '8px',
    borderRadius: '8px',
    border: '1px solid rgba(239, 68, 68, 0.3)',
    background: 'rgba(239, 68, 68, 0.12)',
    color: '#ef4444',
    fontFamily: 'var(--mono)',
    fontSize: '11px',
    fontWeight: 600,
    cursor: 'pointer',
    transition: 'all 0.12s ease',
  },
  debugLog: {
    padding: '8px 10px',
    marginTop: '8px',
    borderRadius: '8px',
    background: 'var(--surface2)',
    border: '1px dashed var(--border2)',
    fontFamily: 'var(--mono)',
    fontSize: '9px',
    color: 'var(--text3)',
    lineHeight: '1.3',
    maxHeight: '100px',
    overflowY: 'auto',
    whiteSpace: 'pre-wrap',
    wordBreak: 'break-word',
  },
  card: {
    border: '1px solid var(--border2)',
    background: 'var(--surface2)',
    borderRadius: '12px',
    padding: '12px 12px',
    marginBottom: '10px',
    boxShadow: '0 0 0 rgba(0,0,0,0)',
    transition: 'transform 0.12s ease, border-color 0.12s ease, background 0.12s ease',
  },
  cardHover: {
    borderColor: 'rgba(61,201,138,0.35)',
    background: 'var(--surface3)',
    transform: 'translateY(-1px)',
  },
  qno: {
    fontSize: '13px',
    fontWeight: 800,
    color: 'var(--text)',
    marginBottom: '8px',
    letterSpacing: '-0.2px',
  },
  url: {
    fontFamily: 'var(--mono)',
    fontSize: '11px',
    color: 'var(--text3)',
    wordBreak: 'break-word',
    overflow: 'hidden',
    textOverflow: 'ellipsis',
    display: '-webkit-box',
    WebkitLineClamp: 2,
    WebkitBoxOrient: 'vertical',
    marginBottom: '10px',
  },
  openBtn: {
    flex: 1,
    border: '1px solid rgba(61,201,138,0.35)',
    background: 'rgba(61,201,138,0.12)',
    color: 'var(--green)',
    padding: '9px 10px',
    borderRadius: '10px',
    cursor: 'pointer',
    fontFamily: 'var(--mono)',
    fontSize: '12px',
    transition: 'all 0.12s ease',
  },
  deleteBtn: {
    flex: 1,
    marginLeft: '8px',
    border: '1px solid rgba(239,68,68,0.35)',
    background: 'rgba(239,68,68,0.12)',
    color: '#ef4444',
    padding: '9px 10px',
    borderRadius: '10px',
    cursor: 'pointer',
    fontFamily: 'var(--mono)',
    fontSize: '12px',
    transition: 'all 0.12s ease',
  },
  buttonRow: {
    display: 'flex',
    flexDirection: 'row',
  },
}

function normalizeRecords(records) {
  if (!Array.isArray(records)) return []
  return records
    .filter(r => r && typeof r === 'object')
    .map(r => ({
      q_no: r.q_no == null ? '' : String(r.q_no),
      pdf_url: r.pdf_url == null ? '' : String(r.pdf_url),
    }))
    .filter(r => r.q_no && r.pdf_url && (r.pdf_url.startsWith('http://') || r.pdf_url.startsWith('https://') || r.pdf_url.startsWith('/')))
}

export default function IndexedPdfSidebar({ refreshKey }) {
  const [records, setRecords] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null) // Now stores error object
  const [query, setQuery] = useState('')
  const [debugLog, setDebugLog] = useState('')
  const [deletingQNo, setDeletingQNo] = useState(null)

  const addDebugLog = (msg, data = null) => {
    const timestamp = new Date().toLocaleTimeString()
    const line = `[${timestamp}] ${msg}`
    setDebugLog(prev => (prev ? prev + '\n' + line : line))
    // ISSUE 7: Enhanced console diagnostics
    console.debug(line)
    if (data !== null) {
      console.debug('  → data:', typeof data === 'object' ? JSON.stringify(data) : data)
    }
  }

  const cancelledRef = React.useRef(false)

  const load = async () => {
    setLoading(true)
    setError(null)
    setDebugLog('')
    // ISSUE 7: Add console group for better diagnostics visibility
    console.group('📂 IndexedPdfSidebar: Load operation')
    addDebugLog('Starting fetch from /indexed-pdfs...')

    try {
      // Check if backend is reachable
      const controller = new AbortController()
      const timeoutId = setTimeout(() => controller.abort(), 5000) // 5s timeout

      addDebugLog('Sending request to backend /indexed-pdfs...')
      const res = await fetch('http://localhost:8000/indexed-pdfs', { signal: controller.signal })
      clearTimeout(timeoutId)


      addDebugLog(`Response status: ${res.status}`)

      if (!res.ok) {
        const errorMsg = `HTTP ${res.status}`
        addDebugLog(`Error: ${errorMsg}`)
        throw new Error(errorMsg)
      }

      addDebugLog('Parsing JSON response...')
      const data = await res.json()
      addDebugLog(`Received ${data?.records?.length || 0} records`)
      // ISSUE 2 FIX: Log indexed PDFs response for diagnostics
      console.log("[INDEXED_PDFS_RESPONSE]", data)

      if (process.env.NODE_ENV === 'development') {
        console.debug('IndexedPdfSidebar /indexed-pdfs data:', data)
      }

      const next = normalizeRecords(data?.records).map(r => {
        // Convert relative paths (like /uploaded-pdf/view/xxx) to absolute URLs
        if (r.pdf_url && r.pdf_url.startsWith('/')) {
          r.pdf_url = 'http://localhost:8000' + r.pdf_url
        }
        return r
      })
      addDebugLog(`Normalized to ${next.length} indexed records`)

      // Note: uploaded PDFs are now included in /indexed-pdfs (both indexed and GridFS URLs)
      // No need to fetch separately - that caused duplicates

      if (!cancelledRef.current) {
        setRecords(next)
        addDebugLog(`✓ Total PDFs loaded: ${next.length}`)
        // ISSUE 2 FIX: Log total records received
        console.log("[INDEXED_PDFS_TOTAL_RECEIVED]", next.length)
      }
    } catch (e) {
      if (cancelledRef.current) return

      let errorObj = {
        type: 'unknown',
        message: 'Unknown error',
        details: '',
      }

      if (e.name === 'AbortError') {
        errorObj = {
          type: 'timeout',
          message: '❌ Backend connection timeout',
          details: 'The backend is not responding (request exceeded 5 seconds)',
        }
        addDebugLog('Error: Request timeout - backend not responding')
      } else if (e instanceof TypeError && e.message.includes('Failed to fetch')) {
        errorObj = {
          type: 'connection',
          message: '❌ Backend connection failed',
          details: 'Cannot connect to backend. Is the server running on http://localhost:8000?',
        }
        addDebugLog('Error: Network error - failed to fetch. Backend unreachable?')
      } else if (e instanceof SyntaxError) {
        errorObj = {
          type: 'json',
          message: '❌ Invalid JSON response',
          details: 'Backend returned invalid JSON. Check server logs.',
        }
        addDebugLog('Error: JSON parse error - invalid response format')
      } else {
        errorObj = {
          type: 'http',
          message: `❌ Backend error: ${e.message}`,
          details: `HTTP error occurred. Check network and backend logs.`,
        }
        addDebugLog(`Error: ${e.message}`)
      }

      setError(errorObj)
    } finally {
      if (!cancelledRef.current) {
        setLoading(false)
        addDebugLog('Load operation completed')
        console.groupEnd()
      }
    }
  }

  const retryLoad = () => {
    addDebugLog('User initiated retry...')
    load()
  }

  const handleDelete = async (qNo) => {
    // Confirmation dialog
    const confirmDelete = window.confirm(`Delete Question No ${qNo}?`)
    if (!confirmDelete) return

    console.log('[PDF_DELETE]', { q_no: qNo })
    setDeletingQNo(qNo)

    let deleted = false

    // Try indexed PDF first
    try {
      const res = await fetch(
        `http://localhost:8000/indexed-pdf/${encodeURIComponent(qNo)}`,
        { method: 'DELETE' }
      )
      if (res.ok) {
        console.log('[PDF_DELETE_INDEXED]', qNo)
        deleted = true
      }
    } catch (e) {
      // Continue to try uploaded
    }

    // Try uploaded PDF if not found in indexed
    if (!deleted) {
      try {
        const res = await fetch(
          `http://localhost:8000/uploaded-pdf/${encodeURIComponent(qNo)}`,
          { method: 'DELETE' }
        )
        if (res.ok) {
          console.log('[PDF_DELETE_UPLOADED]', qNo)
          deleted = true
        }
      } catch (e) {
        // Continue
      }
    }

    if (deleted) {
      console.log('[PDF_DELETE_SUCCESS]', qNo)
      // Immediately remove item from local state
      setRecords(prev => prev.filter(r => r.q_no !== qNo))
    } else {
      console.error('[PDF_DELETE_ERROR]', qNo, 'Not found in indexed or uploaded')
      alert(`Failed to delete: Question ${qNo} not found`)
    }

    setDeletingQNo(null)
  }

  useEffect(() => {
    cancelledRef.current = false
    load()
    return () => {
      cancelledRef.current = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshKey])

  // ISSUE 2 FIX: Log each indexed PDF when rendered
  useEffect(() => {
    if (records.length > 0) {
      records.forEach((pdf, idx) => {
        console.log("[INDEXED_PDF_RENDER]", { q_no: pdf.q_no, pdf_url: pdf.pdf_url, index: idx })
      })
      console.log("[INDEXED_PDF_TOTAL_RENDERED]", records.length)
    }
  }, [records])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return records

    return records.filter(r => {
      const qNo = (r.q_no || '').toLowerCase()
      const pdfUrl = (r.pdf_url || '').toLowerCase()
      return qNo.includes(q) || pdfUrl.includes(q)
    })
  }, [records, query])

  return (
    <aside style={styles.sidebar}>
      <div style={styles.header}>
        <div style={styles.headerTitle}>Indexed PDFs</div>
        <div style={styles.headerMeta}>Total Indexed PDFs: {records.length}</div>

        <div style={styles.searchWrap}>
          <input
            style={styles.searchInput}
            placeholder="Search by Q.No or URL..."
            value={query}
            onChange={e => setQuery(e.target.value)}
          />
        </div>
      </div>

      <div style={styles.list}>
        {loading ? (
          <div style={styles.state}>
            ⏳ Loading PDFs...
            {debugLog && (
              <div style={styles.debugLog}>{debugLog}</div>
            )}
          </div>
        ) : error ? (
          <div>
            <div style={styles.errorBox}>
              <div style={styles.errorTitle}>{error.message}</div>
              <div style={styles.errorDetails}>{error.details}</div>
              
              {error.type === 'connection' && (
                <div style={{ fontSize: '10px', marginTop: '6px', lineHeight: '1.4', color: '#991b1b' }}>
                  💡 Troubleshooting:
                  <br />
                  • Backend running? Run: <code>uvicorn main:app --port 8000</code>
                  <br />
                  • Check CORS settings in config.py
                  <br />
                  • Check browser console for CORS errors
                </div>
              )}

              {error.type === 'timeout' && (
                <div style={{ fontSize: '10px', marginTop: '6px', lineHeight: '1.4', color: '#991b1b' }}>
                  💡 Troubleshooting:
                  <br />
                  • Backend running? Try: <code>curl http://localhost:8000/health</code>
                  <br />
                  • Is /indexed-pdfs endpoint implemented?
                  <br />
                  • Check main.py for the route
                </div>
              )}

              <button
                style={styles.retryBtn}
                onClick={retryLoad}
              >
                ↻ Retry Connection
              </button>

              <div style={styles.debugLog}>
                {debugLog}
              </div>
            </div>
          </div>
        ) : filtered.length === 0 ? (
          <div style={styles.state}>No indexed PDFs found</div>
        ) : (
          filtered.map((r, idx) => (
            <div
              key={`${r.q_no}-${idx}`}
              style={styles.card}
              onMouseEnter={e => Object.assign(e.currentTarget.style, styles.cardHover)}
              onMouseLeave={e => Object.assign(e.currentTarget.style, { transform: 'none', borderColor: 'var(--border2)', background: 'var(--surface2)' })}
            >
              <div style={styles.qno}>Q.{r.q_no}</div>
              <div style={styles.url}>{r.pdf_url}</div>
              <div style={styles.buttonRow}>
                <a
                  href={r.pdf_url}
                  target="_blank"
                  rel="noreferrer"
                  style={{ textDecoration: 'none', flex: 1 }}
                >
                  <div style={styles.openBtn}>Open PDF</div>
                </a>
                <button
                  style={{
                    ...styles.deleteBtn,
                    opacity: deletingQNo === r.q_no ? 0.6 : 1,
                    cursor: deletingQNo === r.q_no ? 'not-allowed' : 'pointer',
                  }}
                  onClick={() => handleDelete(r.q_no)}
                  disabled={deletingQNo === r.q_no}
                >
                  {deletingQNo === r.q_no ? 'Deleting...' : 'Delete'}
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </aside>
  )
}

