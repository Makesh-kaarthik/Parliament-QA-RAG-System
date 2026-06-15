// =========================================================
// useChat.js
// FastAPI + SSE Streaming
// =========================================================

import { useState, useCallback, useRef, useEffect } from "react";


// NOTE: This file intentionally keeps existing streaming logic unchanged.


export const MODELS = [
  {
    id: "llama-3.3-70b-versatile",
    label: "Llama 3.3 70B",
    tag: "Default",
  },
];

export const PIPELINE_STEPS = [
  { id: "query", label: "Query Optimization" },
  { id: "retrieve", label: "BM25 Retrieval" },
  { id: "prompt", label: "Prompt Construction" },
  { id: "llm", label: "Groq Generation" },
];

const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";
const STREAM_URL = `${API_URL}/ask/stream`;

export function useChat() {
  const [messages, setMessages] = useState([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState(null);

  const [activeStep, setActiveStep] = useState(null);
  const [doneSteps, setDoneSteps] = useState([]);
  const [thinkingText, setThinkingText] = useState("");

  const [models, setModels] = useState([]);
  const [selectedModel, setSelectedModel] = useState("llama-3.3-70b-versatile");

  // Fetch available models on mount
  // (keeps existing streaming logic unchanged)
  // Implemented using a mount-time effect.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  // (We do not change any other logic.)

  useEffect(() => {
    fetch(`${API_URL}/models`)
      .then(r => r.json())
      .then(data => {
        if (data.available) setModels(data.available);
        if (data.default) setSelectedModel(data.default);
      })
      .catch(() => {});
  }, []);

  // keep UI in sync

  const abortRef = useRef(null);

  // =========================================================
  // Assistant message helper
  // =========================================================

  const upsertAssistant = useCallback((patch) => {
    setMessages((prev) => {
      const last = prev[prev.length - 1];

      if (last?.role === "assistant") {
        return [
          ...prev.slice(0, -1),
          {
            ...last,
            ...patch,
          },
        ];
      }

      return [
        ...prev,
        {
          id: Date.now(),
          role: "assistant",
          content: "",
          sources: [],
          ...patch,
        },
      ];
    });
  }, []);

  // =========================================================
  // Send Question
  // =========================================================

  const sendQuestion = useCallback(
    async (question) => {
      if (!question.trim() || isStreaming) return;

      setError(null);
      setIsStreaming(true);

      setActiveStep("query");
      setDoneSteps([]);
      setThinkingText("Optimizing query...");

      // User message
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now(),
          role: "user",
          content: question,
        },
      ]);

      // Assistant placeholder
      upsertAssistant({
        content: "",
        sources: [],
        thinking: true,
        streaming: true,
      });

      const controller = new AbortController();
      abortRef.current = controller;

      try {
        const response = await fetch(STREAM_URL, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            question,
            model: selectedModel,
          }),
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(`Server error: ${response.status}`);
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        let buffer = "";
        let firstTokenReceived = false;

        while (true) {
          const { done, value } = await reader.read();

          if (done) break;

          buffer += decoder.decode(value, { stream: true });

          const lines = buffer.split("\n");
          buffer = lines.pop();

          for (const line of lines) {
            if (!line.startsWith("data: ")) continue;

            let parsed;

            try {
              parsed = JSON.parse(line.slice(6));
            } catch {
              continue;
            }

            switch (parsed.event) {
              case "sources":
                setDoneSteps(["query"]);
                setActiveStep("retrieve");
                setThinkingText("Searching parliament records...");

                upsertAssistant({
                  thinking: false,
                  streaming: true,
                  sources: parsed.sources ?? [],
                  optimizedQuery: parsed.optimized_query,
                  model: parsed.model,
                });

                setDoneSteps(["query", "retrieve"]);
                setActiveStep("prompt");
                setThinkingText("Preparing context...");
                break;

              case "token":
                if (!firstTokenReceived) {
                  firstTokenReceived = true;

                  setDoneSteps([
                    "query",
                    "retrieve",
                    "prompt",
                  ]);

                  setActiveStep("llm");
                  setThinkingText("Generating answer...");
                }

                setMessages((prev) => {
                  const last = prev[prev.length - 1];

                  if (last?.role !== "assistant") {
                    return prev;
                  }

                  return [
                    ...prev.slice(0, -1),
                    {
                      ...last,
                      streaming: true,
                      content:
                        (last.content ?? "") +
                        (parsed.content ?? ""),
                    },
                  ];
                });

                break;

              case "done":
                setDoneSteps([
                  "query",
                  "retrieve",
                  "prompt",
                  "llm",
                ]);

                setActiveStep(null);

                upsertAssistant({
                  streaming: false,
                });

                break;

              case "error":
                setError(parsed.message);
                break;

              default:
                break;
            }
          }
        }
      } catch (err) {
        if (err.name === "AbortError") {
          upsertAssistant({
            content: "[Response cancelled]",
            streaming: false,
          });
        } else {
          setError(err.message);

          upsertAssistant({
            content: "[Error receiving response]",
            streaming: false,
          });
        }
      } finally {
        setIsStreaming(false);
        abortRef.current = null;
      }
    },
    [isStreaming, selectedModel, upsertAssistant]
  );

  // =========================================================
  // Cancel Stream
  // =========================================================

  const cancelStream = useCallback(() => {
    abortRef.current?.abort();
  }, []);

  return {
    messages,

    loading: isStreaming,
    error,

    activeStep,
    doneSteps,
    thinkingText,

    sendQuestion,
    cancelStream,

    models,
    selectedModel,
    setSelectedModel,
  };

}