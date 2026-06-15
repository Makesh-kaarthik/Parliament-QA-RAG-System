# TODO

- [ ] Implement real-time indexing progress (based on PDF URL row completion) without changing retrieval logic.
- [ ] Add a backend SSE endpoint for `/index/xlsx/progress` that streams progress events while running the existing pipeline.
- [ ] Modify `UploadDialog.jsx` to consume SSE and update the progress bar with real percentages.
- [ ] Keep existing `/index/xlsx` endpoint intact for compatibility.
- [ ] Test locally: run backend, upload a small XLSX, then a large one; verify progress increases until success/error.
- [ ] Update error display to show backend error details.

