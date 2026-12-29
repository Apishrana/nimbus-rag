# Nimbus | Ask Google Drive

A single-user FastAPI service for a curated Google Drive folder or a local directory. Both modes use the same extraction, FAISS retrieval and Ollama generation pipeline. The included Nimbus data is fictional.

## Run locally

Use Python 3.12, Tesseract with English data and a running Ollama service. On macOS install missing tools with Homebrew. On Linux install tesseract-ocr and libgomp1. Start Ollama in another terminal with `ollama serve` if needed.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama pull nomic-embed-text
ollama pull qwen2.5:1.5b
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Visit the [web app](http://127.0.0.1:8000/) to sync documents, ask questions and expand source excerpts. Recent questions last until you reload the page. For API calls, open the [interactive API docs](http://127.0.0.1:8000/docs). In a second terminal run

```sh
curl -X POST http://127.0.0.1:8000/sync-drive
curl http://127.0.0.1:8000/ask -H 'Content-Type: application/json' \
  -d '{"query":"What is our refund policy?","folder":"Policies","k":3}'
```

Only query is required. Optional filters include an exact file_name and a folder path relative to the root. k ranges from 1 to 6. Responses contain answer, sources and evidence with document IDs, paths, page numbers and passages. DOCX and text use logical page 1. GET /health reports the active connector and document count.

## Use Google Drive

1. Enable the Google Drive API in your Google Cloud project. Create a service account and store its JSON key outside the checkout. Share only the intended folder with its email as Viewer.
2. For a sample run, follow the included [fixture guide](nimbus_sample_data/README.txt). Native Google Docs export as DOCX to preserve tables. Copy the folder ID from the Drive URL after /folders/.
3. Set these variables in the server shell and restart the server. Call POST /sync-drive again.

```sh
export GOOGLE_APPLICATION_CREDENTIALS=/absolute/path/to/service-account.json
export DRIVE_FOLDER_ID=your_folder_id
```

The service uses read-only Drive access. It never uploads, converts or deletes remote files. To try incremental changes see the [sync scenario](nimbus_sample_data/sync_changes/INSTRUCTIONS.txt). The current refund window should change from 14 to 10 days, the security citation should change name and deleted leave information should disappear.

## How it works

- **connectors/** walks paginated Drive listings recursively or reads LOCAL_DIR (default nimbus_sample_data/drive_upload). Archive and Restricted folders are excluded by name. Shortcuts are skipped.
- **processing/** extracts text with pypdf, renders empty PDF pages with PDFium for Tesseract OCR, expands Word table rows with column names, and decodes UTF-8 or Latin-1. Page and section boundaries, short line overlap and repeated table headings keep passages readable. Files over 20 MiB, encrypted PDFs and malformed inputs appear in the skip report.
- **embedding/** batches up to 32 passages via Ollama and caches 256 query embeddings. Override OLLAMA_URL, EMBED_MODEL or CHAT_MODEL as needed.
- **search/** saves text, vectors and metadata together at INDEX_PATH (default .data/index.json). Sync enumerates the tree, checks versions, reuses matching content hashes and atomically replaces the snapshot. Listing, download or embedding errors abort publication. Unreadable files are retried on later syncs. A changed root or embedding model requires a new sync. Remove the local snapshot and resync after changing parsing rules.
- **api/** runs synchronous handlers in FastAPI's thread pool. Queries filter metadata before building an exact cosine FAISS index in memory, then rerank with keyword overlap. Close matches supply the chat context. A grade/tier lookup narrows the sample expense table to the matching row. Low relevance, model abstention and unsupported numeric tokens yield an unknown answer.

## Verification

Run `python -m pytest -q` for local parsing, simulated Drive HTTP calls, API and incremental tests. Run `python sample.py` from the repository root with default local settings for the real model demo. See [sample results](SAMPLES.md).

## Docker

With Docker Desktop and Ollama running on the host, make sure the container can reach the host Ollama endpoint.

```sh
docker build -t nimbus .
docker run --rm -p 127.0.0.1:8000:8000 -v nimbus-data:/app/.data nimbus
```

## Deployment limits

Use one worker and a trusted local machine. The snapshot contains plaintext and the API has no user authentication or per-user Drive permissions. Folder exclusions are a convenience, not an access control boundary. The whole corpus must fit in memory. For larger deployments persist the FAISS index, enforce ACLs and isolate file parsers. Injection pattern filtering and numerical checks are partial safeguards. Verify citations for important decisions. Ollama receives retrieved text, so keep its endpoint local for private documents.

Exact Word table lookups return the matched row label and requested fields directly to avoid mixing nearby numbers. The test suite uses fake vectors and a fake generator for repeatability. The sample runner uses the configured Ollama models.
