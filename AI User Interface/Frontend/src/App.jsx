import React, { useState } from 'react'
import Sidebar from './components/Sidebar'
import ChatWindow from './components/ChatWindow'
import InputBar from './components/InputBar'
import IndexedPdfSidebar from './components/IndexedPdfSidebar'
import UploadDialog from './components/UploadDialog'
import MongoStatusCard from './components/MongoStatusCard'
import DatasetLinks from './components/DatasetLinks'
import { useChat } from './hooks/useChat' // ← added MODELS

export default function App() {
  const {
    messages,
    loading,
    activeStep,
    doneSteps,
    thinkingText,
    sendQuestion,
    cancelStream,
    models,
    selectedModel,
    setSelectedModel,
  } = useChat()

  const [prefill, setPrefill] = useState('')
  const [uploadOpen, setUploadOpen] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)

  return (
    <div style={{ display: 'flex', height: '100vh', overflow: 'hidden' }}>
      <Sidebar activeStep={activeStep} doneSteps={doneSteps} />

      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {/* Topbar */}
        <div style={{
          height: '56px',
          borderBottom: '1px solid var(--border)',
          display: 'flex',
          alignItems: 'center',
          padding: '0 24px',
          flexShrink: 0,
          gap: '12px',
        }}>
          <div>
            <div style={{ fontSize: '14px', fontWeight: 600, color: 'var(--text)' }}>
              Parliament Q&amp;A
            </div>
            <div style={{ fontFamily: 'var(--mono)', fontSize: '11px', color: 'var(--text3)' }}>
              Lok Sabha · Budget Session 2026 · sansad.in
            </div>
          </div>

          <MongoStatusCard />
          <DatasetLinks />

          <div style={{ marginLeft: 'auto', display: 'flex', gap: '8px', alignItems: 'center' }}>
            <button
              onClick={() => setUploadOpen(true)}
              disabled={loading}
              style={{
                fontFamily: 'var(--mono)',
                fontSize: '11px',
                padding: '6px 12px',
                borderRadius: '20px',
                border: '1px solid var(--border2)',
                background: 'var(--surface2)',
                color: 'var(--text)',
                cursor: loading ? 'not-allowed' : 'pointer',
                opacity: loading ? 0.6 : 1,
                transition: 'all 0.12s ease',
              }}
              title="Upload XLSX dataset and index a chosen number of questions"
            >
              Upload &amp; Index
            </button>

            <span style={{
              fontFamily: 'var(--mono)',
              fontSize: '11px',
              padding: '3px 10px',
              borderRadius: '20px',
              border: '1px solid var(--border2)',
              color: 'var(--text2)',
              letterSpacing: '0.3px',
            }}>
              Groq / Llama 3.3 70B
            </span>

            <span style={{
              fontFamily: 'var(--mono)', fontSize: '11px',
              padding: '3px 10px', borderRadius: '20px',
              border: '1px solid rgba(61,201,138,0.3)',
              color: 'var(--green)', background: 'var(--green-dim)', letterSpacing: '0.3px',
            }}>
              ● Live
            </span>
          </div>
        </div>

        <ChatWindow
          messages={messages}
          loading={loading}
          thinkingText={thinkingText}
          onSuggest={setPrefill}
        />

        <InputBar
          onSend={sendQuestion}
          onCancel={cancelStream}
          loading={loading}
          prefill={prefill}
          onPrefillConsumed={() => setPrefill('')}
          models={models}
          selectedModel={selectedModel}
          onModelChange={setSelectedModel}
        />
      </div>

      <IndexedPdfSidebar refreshKey={refreshKey} />

      <UploadDialog
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onSuccess={() => setRefreshKey(k => k + 1)}
      />
    </div>
  )
}

