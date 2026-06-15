import React from 'react';

const MODEL_FRIENDLY_NAMES = {
  "meta-llama/llama-3.1-8b-instruct": "Llama 3.1 8B",
  "google/gemma-3-4b-it": "Gemma 3 4B",
  "microsoft/phi-4-mini-instruct": "Phi-4 Mini",
  "mistralai/ministral-8b-2512": "Ministral 8B",
  "qwen/qwen-2.5-7b-instruct": "Qwen 2.5 7B",
};



export default function ModelSelector({ models, selectedModel, onChange }) {
  return (
    <label style={{ display: 'block', width: '100%', marginBottom: '10px' }}>
      <div style={{
        fontFamily: 'var(--mono)',
        fontSize: '10px',
        textTransform: 'uppercase',
        letterSpacing: '1px',
        color: 'var(--text3)',
        padding: '0 8px',
        marginBottom: '6px',
      }}>
        Model
      </div>
      <select
        value={selectedModel}
        onChange={(e) => onChange(e.target.value)}

        style={{
          width: '100%',
          padding: '10px 12px',
          borderRadius: '10px',
          border: '1px solid var(--border)',
          background: 'var(--surface2)',
          color: 'var(--text)',
          fontFamily: 'var(--mono)',
          fontSize: '12px',
          outline: 'none',
        }}
      >
        {(models || []).map((m) => (
          <option key={m} value={m}>
            {MODEL_FRIENDLY_NAMES[m] || m}
          </option>
        ))}
      </select>
    </label>
  );
}

