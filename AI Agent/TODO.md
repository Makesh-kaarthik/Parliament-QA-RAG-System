# TODO — Remove Evaluation Framework (without touching retrieval)

- [x] Step 1: Update `AI Agent/main.py` to remove imports/schemas and routes: `/evaluate`, `/benchmark`, `/eval/models`.
- [x] Step 2: Delete evaluation subsystem files (including `AI Agent/retrieval/eval_retrieval.py`).
- [ ] Step 3: Remove evaluation-only model modules if they are not required by chat.
- [x] Step 4: Keep Groq + retrieval settings intact in `AI Agent/config.py`.
- [x] Step 5: Clean `AI Agent/requirements.txt` by removing evaluation-only deps.
- [ ] Step 6: Verify no broken imports and confirm `uvicorn main:app` starts; confirm required endpoints.

---

## Frontend (evaluation dashboard) cleanup
- [x] Delete `AI User Interface/Frontend/src/benchmark.jsx`
- [x] Delete `AI User Interface/Frontend/src/benchmark/BenchmarkApp.jsx`
- [ ] Remove navigation/linking to the benchmark dashboard (if any)

