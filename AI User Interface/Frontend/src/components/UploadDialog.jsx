import React, { useEffect, useMemo, useState } from "react";

export default function UploadDialog({
  open,
  onClose,
  onSuccess,
  apiUrl = import.meta.env.VITE_API_URL || "http://localhost:8000",
}) {
  const [file, setFile] = useState(null);
  const [stage, setStage] = useState("idle"); // idle | getting_info | ready_to_index | indexing | success | error
  const [error, setError] = useState(null);

  const [totalQuestions, setTotalQuestions] = useState(null);
  const [startRow, setStartRow] = useState(1);
  const [endRow, setEndRow] = useState(100);

  const [fileName, setFileName] = useState("");
  const [indexingProgress, setIndexingProgress] = useState(0); // 0-100 for progress bar
  const [donePayload, setDonePayload] = useState(null); // Store done event payload for diagnostics

  const isPdf = useMemo(() => {
    if (!file) return false;
    return (
      file.type === "application/pdf" ||
      file.name.toLowerCase().endsWith(".pdf")
    );
  }, [file]);

  const isXlsx = useMemo(() => {
    if (!file) return false;
    return (
      file.type === "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" ||
      file.name.toLowerCase().endsWith(".xlsx")
    );
  }, [file]);

  useEffect(() => {
    if (!open) return;

    setFile(null);
    setStage("idle");
    setError(null);
    setTotalQuestions(null);
    setStartRow(1);
    setEndRow(100);

    setFileName("");
    setIndexingProgress(0);
    setDonePayload(null); // FIX: Reset done payload on new file
  }, [open]);

  const close = () => onClose?.();

  const fetchXlsxInfo = async (xlsxFile) => {
    setError(null);
    setStage("getting_info");

    const form = new FormData();
    form.append("file", xlsxFile);

    const res = await fetch(`${apiUrl}/xlsx/info`, { method: "POST", body: form });
    const data = await res.json().catch(() => ({}));

    console.error("xlsx/info response:", data);

    if (!res.ok) {
      throw new Error(data?.error || data?.details || `HTTP ${res.status}`);
    }

    if (data?.success === false) {
      throw new Error(data?.error || "Failed to parse XLSX");
    }

    if (typeof data?.total_questions !== "number") {
      throw new Error(
        "Failed to retrieve total_questions from XLSX.\n\nThe uploaded file does not contain valid question records (q_no), or the backend returned an unexpected payload."
      );
    }

    if (data.total_questions <= 0) {
      throw new Error(
        "No question links were found in the uploaded XLSX.\n\nPossible causes:\n- Empty spreadsheet\n- Missing q_no column\n- Invalid XLSX format\n- Parsing failure in backend"
      );
    }

    setTotalQuestions(data.total_questions);
    setStage("ready_to_index");
    setFileName(xlsxFile.name);
  };

  const validate = () => {
    if (!file) return { ok: false, msg: "Upload XLSX or PDF first." };
    if (!isXlsx && !isPdf) return { ok: false, msg: "Only PDF and XLSX files are supported." };

    const s = Number(startRow);
    const e = Number(endRow);

    if (!Number.isFinite(s) || s < 1) return { ok: false, msg: "Start Row must be >= 1." };
    if (!Number.isFinite(e) || e < s) return { ok: false, msg: "End Row must be >= Start Row." };
    if (totalQuestions != null && e > totalQuestions) {
      return { ok: false, msg: `End Row must be <= ${totalQuestions}.` };
    }

    return { ok: true, msg: "" };

  };

  const safeReadResponseBody = async (res) => {
    try {
      return await res.text();
    } catch {
      return "";
    }
  };

  const tryParseBackendError = (text) => {
    const normalized = typeof text === "string" ? text : "";

    let json = null;
    try {
      json = JSON.parse(normalized);
    } catch {
      json = null;
    }

    const extracted = {
      error: json?.error,
      detail: json?.detail,
      message: json?.message,
      traceback: json?.traceback,
      stderr: json?.stderr,
      logs: json?.logs,
    };

    const nested = json?.payload || json?.data || json?.result;
    if (!extracted.message && nested && typeof nested === "object") {
      extracted.error = extracted.error ?? nested?.error;
      extracted.detail = extracted.detail ?? nested?.detail;
      extracted.message = extracted.message ?? nested?.message;
      extracted.traceback = extracted.traceback ?? nested?.traceback;
      extracted.stderr = extracted.stderr ?? nested?.stderr;
      extracted.logs = extracted.logs ?? nested?.logs;
    }

    const parsedError = json ?? null;
    return { parsedError, extracted };
  };

  const extractLogText = (extracted) => {
    const traceback = extracted?.traceback;
    const stderr = extracted?.stderr;
    const logs = extracted?.logs;

    if (typeof traceback === "string" && traceback.trim()) return traceback;
    if (typeof stderr === "string" && stderr.trim()) return stderr;
    if (typeof logs === "string" && logs.trim()) return logs;
    return null;
  };

  const buildIndexingErrorUI = ({ status, statusText, responseBodyText, extracted }) => {
    const backendError = extracted?.error || extracted?.message || `HTTP ${status}`;
    const detail = extracted?.detail || "";
    const logsText = extractLogText(extracted);

    const responseBodyFallback =
      typeof responseBodyText === "string" && responseBodyText.trim()
        ? responseBodyText.trim().slice(0, 6000)
        : "";

    const detailsBlock = detail || responseBodyFallback;

    return {
      message: `Indexing failed.\nError: ${backendError}`,
      details: detailsBlock,
      logs: logsText,
      _debug: {
        status,
        statusText,
        responseBodyText: responseBodyFallback,
        extracted,
      },
    };
  };

  const startIndexing = async () => {
    const v = validate();
    if (!v.ok) {
      setStage("error");
      setError({ message: v.msg, details: "" });
      return;
    }

    setStage("indexing");
    setError(null);
    setIndexingProgress(0);

    const form = new FormData();
    form.append("file", file);
    form.append("start_pdf_index", String(startRow));
    form.append("end_pdf_index", String(endRow));

    // Detect PDF vs XLSX and call appropriate endpoint
    const isPdfFile = file?.name?.toLowerCase().endsWith(".pdf");
    const endpoint = isPdfFile ? `${apiUrl}/index/pdf` : `${apiUrl}/index/xlsx/progress`;

    try {
      const res = await fetch(endpoint, {
        method: "POST",
        body: form,
        headers: {
          Accept: "text/event-stream",
        },
      });

      if (!res.ok || !res.body) {
        const responseBodyText = await safeReadResponseBody(res);
        const { parsedError, extracted } = tryParseBackendError(responseBodyText);

        console.error("Indexing failed:", {
          status: res.status,
          statusText: res.statusText,
          responseBody: responseBodyText,
          parsedError,
        });

        const uiErr = buildIndexingErrorUI({
          status: res.status,
          statusText: res.statusText,
          responseBodyText,
          extracted,
          parsedError,
        });

        setStage("error");
        setError({ message: uiErr.message, details: uiErr.details, logs: uiErr.logs });
        setIndexingProgress(0);
        return;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      const finishSuccess = (payload) => {
        setIndexingProgress(100);
        setStage("success");
        // FIX: Store payload for diagnostics display
        setDonePayload(payload);

        // Check if PDF or XLSX for logging
        const isPdfFile = file?.name?.toLowerCase().endsWith(".pdf");

        if (isPdfFile) {
          console.log("[PDF_UPLOAD_SUCCESS]", payload);
        }

        // FIX: Log detailed diagnostics for debugging
        const requestedRows = endRow - startRow + 1;
        const actualExported = payload?.exported_records_count ?? 0;
        const pdfChunks = payload?.indexed_pdf_chunks ?? 0;
        console.log(`[UploadDialog] Indexing complete:
          Requested PDF records: ${startRow}-${endRow} (${requestedRows} records)
          Exported records: ${actualExported}
          PDF chunks: ${pdfChunks}
          Full payload:`, payload);

        const closeTimer = setTimeout(() => {
          onSuccess?.({
            indexed_questions: actualExported,
            pdf_chunks: pdfChunks,
            start_pdf_index: startRow,
            end_pdf_index: endRow,
            total_questions: totalQuestions,
          });

          onClose?.();
        }, 2000);
        return () => clearTimeout(closeTimer);
      };

      const finishError = (payload) => {
        const isPdfFile = file?.name?.toLowerCase().endsWith(".pdf");

        if (isPdfFile) {
          console.log("[PDF_UPLOAD_ERROR]", payload);
        }

        const extracted = {
          error: payload?.error,
          detail: payload?.detail,
          message: payload?.message,
          traceback: payload?.traceback,
          stderr: payload?.stderr,
          logs: payload?.logs,
        };

        const logsText = extractLogText(extracted);
        const backendError = extracted?.error || extracted?.message || "Indexing failed";
        const detail = extracted?.detail || payload?.details || "";

        setStage("error");
        setError({
          message: `Indexing failed.\nError: ${backendError}`,
          details: detail,
          logs: logsText,
        });
        setIndexingProgress(0);
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });

        // Backend emits: `data: {"event":"progress","percent":...}\n\n`
        // Chunking can split JSON, so extract only complete blocks.
        const re = /data:\s*(\{[\s\S]*?\})\s*\n\n/g;
        let match;
        let lastIndex = 0;

        while ((match = re.exec(buffer)) !== null) {
          lastIndex = match.index + match[0].length;

          try {
            const evt = JSON.parse(match[1]);

            if (evt.event === "progress") {
              console.log(`[UploadDialog] Progress: ${evt.percent}% (completed=${evt.completed}, total=${evt.total})`);
              if (typeof evt.percent === "number") setIndexingProgress(evt.percent);
            } else if (evt.event === "done") {
              finishSuccess(evt);
              return;
            } else if (evt.event === "error") {
              finishError(evt);
              return;
            }
          } catch {
            // ignore malformed SSE chunks
          }
        }

        if (lastIndex > 0) buffer = buffer.slice(lastIndex);
      }

      // If stream ended without done/error
      setStage("error");
      setError({
        message: "Indexing failed\nError: Unknown error",
        details: "Stream ended unexpectedly.",
        logs: null,
      });
      setIndexingProgress(0);
    } catch (err) {
      const msg = String(err?.message || err);
      console.error("Indexing failed (network exception):", err);

      setStage("error");
      setError({
        message: `Network error while indexing:\n${msg}`,
        details: "",
        logs: null,
      });
      setIndexingProgress(0);
    }
  };

  if (!open) return null;

  const overlayStyle = {
    position: "fixed",
    inset: 0,
    background: "rgba(0,0,0,0.55)",
    zIndex: 50,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    padding: 16,
  };

  const modalStyle = {
    width: 600,
    maxWidth: "100%",
    borderRadius: 14,
    background: "var(--surface)",
    border: "1px solid var(--border2)",
    boxShadow: "0 18px 60px rgba(0,0,0,0.45)",
    padding: 16,
  };

  const btnStyle = {
    padding: "10px 12px",
    borderRadius: 10,
    border: "1px solid var(--border2)",
    background: "var(--surface2)",
    color: "var(--text)",
    fontFamily: "var(--mono)",
    fontSize: 12,
    cursor: "pointer",
    transition: "all 0.12s ease",
  };

  return (
    <div
      style={overlayStyle}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <div style={modalStyle}>
        <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
          <div style={{ flex: 1 }}>
            <div
              style={{
                fontWeight: 800,
                color: "var(--text)",
                fontSize: 16,
                marginBottom: 6,
              }}
            >
              Dataset / PDF Upload
            </div>
            <div
              style={{
                fontFamily: "var(--mono)",
                fontSize: 12,
                color: "var(--text3)",
                lineHeight: 1.4,
              }}
            >
              Upload your dataset and explicitly choose how many questions to index.
            </div>
          </div>
          <button
            onClick={close}
            style={{
              ...btnStyle,
              width: 40,
              height: 40,
              padding: 0,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
            title="Close"
          >
            ✕
          </button>
        </div>

        <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
            <input
              type="file"
              accept=".xlsx,.pdf,application/pdf,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                if (!f) return;

                // Development logging
                console.log("[UPLOAD_TYPE]", f.type);
                console.log("[UPLOAD_NAME]", f.name);

                setFile(f);
                setTotalQuestions(null);
                setStage("idle");
                setError(null);

                // Check if PDF
                const isPdfFile = f.name.toLowerCase().endsWith(".pdf");
                const isXlsxFile = f.name.toLowerCase().endsWith(".xlsx");

                if (isPdfFile) {
                  console.log("[PDF_UPLOAD_START]");
                  setFileName(f.name);
                  setStage("ready_to_index");
                  return;
                }

                // XLSX flow - call /xlsx/info
                try {
                  await fetchXlsxInfo(f);
                } catch (err) {
                  setStage("error");
                  setError({ message: "Failed to inspect uploaded file.", details: String(err?.message || err) });
                }
              }}
              disabled={stage === "indexing" || stage === "getting_info"}
            />

            {fileName ? (
              <span style={{ fontFamily: "var(--mono)", fontSize: 12, color: "var(--text2)" }}>
                File: <span style={{ color: "var(--text)" }}>{fileName}</span>
              </span>
            ) : null}

            {stage === "getting_info" ? (
              <span style={{ fontFamily: "var(--mono)", fontSize: 12, color: "var(--text3)" }}>Analyzing file...</span>
            ) : null}
          </div>

          {stage === "indexing" || stage === "success" ? (
            <div style={{ marginTop: 12 }}>
              <div style={{ fontFamily: "var(--mono)", fontSize: 12, color: "var(--text3)", marginBottom: 6 }}>
                Indexing Progress
              </div>
              <div
                style={{
                  width: "100%",
                  height: 24,
                  borderRadius: 10,
                  border: "1px solid var(--border2)",
                  background: "var(--surface2)",
                  overflow: "hidden",
                  position: "relative",
                }}
              >
                <div
                  style={{
                    height: "100%",
                    width: `${indexingProgress}%`,
                    background: "linear-gradient(90deg, rgba(61,201,138,0.5) 0%, rgba(61,201,138,0.8) 100%)",
                    transition: "width 0.3s ease",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    position: "relative",
                  }}
                >
                  {indexingProgress > 10 && (
                    <span
                      style={{
                        fontFamily: "var(--mono)",
                        fontSize: 11,
                        color: "var(--text)",
                        fontWeight: 600,
                      }}
                    >
                      {Math.round(indexingProgress)}%
                    </span>
                  )}
                </div>
              </div>
            </div>
          ) : null}

          <div style={{ marginTop: 12 }}>
            <div style={{ fontFamily: "var(--mono)", fontSize: 12, color: "var(--text3)", marginBottom: 6 }}>
              Total PDF URL Rows Found
            </div>
            <div
              style={{
                fontFamily: "var(--mono)",
                fontSize: 14,
                color: "var(--text)",
                padding: "8px 10px",
                borderRadius: 10,
                border: "1px solid var(--border2)",
                background: "var(--surface2)",
                minHeight: 34,
                display: "flex",
                alignItems: "center",
              }}
            >
              {totalQuestions == null ? "—" : totalQuestions}
            </div>
          </div>

          {error || totalQuestions == null || totalQuestions <= 0 ? null : (
            <div style={{ marginTop: 12 }}>
              <div style={{ fontFamily: "var(--mono)", fontSize: 12, color: "var(--text3)", marginBottom: 6 }}>
                PDF Record Range To Index
              </div>

              <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
                <input
                  type="number"
                  value={startRow}
                  onChange={(e) => setStartRow(Number(e.target.value))}
                  disabled={totalQuestions == null || stage === "indexing" || stage === "getting_info"}
                  style={{
                    width: 140,
                    padding: "10px 10px",
                    borderRadius: 10,
                    border: "1px solid var(--border2)",
                    background: "var(--surface2)",
                    color: "var(--text)",
                    fontFamily: "var(--mono)",
                    fontSize: 12,
                    outline: "none",
                  }}
                  min={1}
                  max={totalQuestions == null ? undefined : totalQuestions}
                />

                <span style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--text3)" }}>to</span>

                <input
                  type="number"
                  value={endRow}
                  onChange={(e) => setEndRow(Number(e.target.value))}
                  disabled={totalQuestions == null || stage === "indexing" || stage === "getting_info"}
                  style={{
                    width: 140,
                    padding: "10px 10px",
                    borderRadius: 10,
                    border: "1px solid var(--border2)",
                    background: "var(--surface2)",
                    color: "var(--text)",
                    fontFamily: "var(--mono)",
                    fontSize: 12,
                    outline: "none",
                  }}
                  min={startRow}
                  max={totalQuestions == null ? undefined : totalQuestions}
                />

                <span style={{ fontFamily: "var(--mono)", fontSize: 11, color: "var(--text3)" }}>
                  Inclusive range of PDF records.
                </span>
              </div>
            </div>
          )}


          {error ? (
            <div
              style={{
                marginTop: 12,
                padding: 12,
                borderRadius: 10,
                border: "1px solid rgba(239,68,68,0.3)",
                background: "rgba(239,68,68,0.08)",
                color: "#ef4444",
                fontFamily: "var(--mono)",
                fontSize: 11,
                lineHeight: 1.4,
              }}
            >
              <div style={{ fontWeight: 800, marginBottom: 4, whiteSpace: "pre-wrap" }}>
                ✖ {error.message}
              </div>
              {error.details ? (
                <div style={{ color: "#b91c1c", fontSize: 10, whiteSpace: "pre-wrap" }}>{error.details}</div>
              ) : null}

              {error.logs ? (
                <details style={{ marginTop: 10 }}>
                  <summary style={{ cursor: "pointer", fontWeight: 700, fontSize: 11 }}>
                    View Error Log
                  </summary>
                  <pre
                    style={{
                      marginTop: 8,
                      padding: 10,
                      borderRadius: 10,
                      border: "1px solid rgba(239,68,68,0.25)",
                      background: "rgba(239,68,68,0.10)",
                      color: "#b91c1c",
                      fontSize: 10,
                      whiteSpace: "pre-wrap",
                      wordBreak: "break-word",
                      overflowX: "auto",
                    }}
                  >
                    {error.logs}
                  </pre>
                </details>
              ) : null}
            </div>
          ) : null}

          {stage === "success" ? (
            <div
              style={{
                marginTop: 12,
                padding: 12,
                borderRadius: 10,
                border: "1px solid rgba(61,201,138,0.3)",
                background: "rgba(61,201,138,0.08)",
                color: "#22c55e",
                fontFamily: "var(--mono)",
                fontSize: 12,
                lineHeight: 1.4,
                textAlign: "center",
              }}
            >
              {/* FIX: Display actual exported records from donePayload */}
              <div style={{ fontWeight: 800, marginBottom: 4 }}>✓ Indexing Complete!</div>
              <div style={{ fontSize: 11, color: "rgba(34,197,94,0.8)" }}>
                {(() => {
                  const actual = Math.max(0, (donePayload?.exported_records_count ?? 0));
                  const chunks = donePayload?.indexed_pdf_chunks ?? 0;
                  const requested = Math.max(0, (endRow - startRow + 1));
                  return actual === requested
                    ? `Exported ${actual} record${actual !== 1 ? "s" : ""} → ${chunks} chunks`
                    : `Exported ${actual}/${requested} records → ${chunks} chunks`;
                })()}
              </div>

              <div style={{ fontSize: 10, color: "rgba(34,197,94,0.6)", marginTop: 6 }}>Closing in 2 seconds...</div>
            </div>
          ) : null}

          <div style={{ marginTop: 16, display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button
              style={btnStyle}
              onClick={close}
              disabled={stage === "indexing" || stage === "getting_info" || stage === "success"}
            >
              Cancel
            </button>
            <button
              style={{
                ...btnStyle,
                border: "1px solid rgba(61,201,138,0.35)",
                background: "rgba(61,201,138,0.12)",
                color: "var(--green)",
                cursor: stage === "ready_to_index" ? "pointer" : "not-allowed",
                opacity: stage === "ready_to_index" ? 1 : 0.5,
              }}
              onClick={startIndexing}
              disabled={stage !== "ready_to_index" || !!error}
              title={
                stage === "indexing"
                  ? "Indexing in progress..."
                  : error
                    ? "Fix file analysis error first"
                    : stage !== "ready_to_index"
                      ? "Upload XLSX or PDF first"
                      : "Start indexing"
              }
            >
              {stage === "indexing" ? "Indexing..." : stage === "success" ? "✓ Indexed" : "Start Indexing"}
            </button>
          </div>

          <div style={{ marginTop: 12, fontFamily: "var(--mono)", fontSize: 10, color: "var(--text3)", lineHeight: 1.4 }}>
            Note: indexing can take a while. Chat functionality remains unchanged.
          </div>
        </div>
      </div>
    </div>
  );
}

