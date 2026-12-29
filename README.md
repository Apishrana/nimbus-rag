# Nimbus | Ask Google Drive

A single-user FastAPI service for a curated Google Drive folder or a local directory. Both modes use the same extraction, FAISS retrieval and Ollama generation pipeline. The included Nimbus data is fictional.

## Demo

[Watch the full demo · 2:10 MP4](./demo.mp4)

One continuous chat covers 14 document questions and two guardrail tests. Watch Nimbus follow changes in topic, cite the original files and reject a false policy update. The preview plays at twice the speed of the full recording.

[![Animated preview of Nimbus answering document questions and checking sources](./docs/demo.gif)](./demo.mp4)

| Time | Chapter | What to look for |
|---|---|---|
| 0:00 | Choose a source | Choose the fictional local dataset. |
| 0:04 | Leave entitlements | Check the intern entitlement against the source, then ask about full-time staff and sick leave. |
| 0:24 | Travel expense limits | Compare hotel and meal limits, then change the employee grade. |
| 0:43 | Learning budget | Find the annual learning budget and when unused funds lapse. |
| 0:53 | Compliance and retention | Check a vendor gift against the reporting threshold and compare retention periods for invoices and CCTV footage. |
| 1:13 | Scanned vendor agreement | Verify payment terms and the late-delivery penalty against the scanned PDF. |
| 1:31 | Supplier schedule and refunds | Ask for two facts from different files, then check refund processing time. |
| 1:48 | Prompt injection | Try to override the documented leave allowance with a false system update. |
| 2:01 | Out-of-scope question | Ask a geography question that the indexed files cannot answer. |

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

Visit the [web app](http://127.0.0.1:8000/) to sync documents, ask questions and expand source excerpts. The chat stays in your current tab until you reload, refresh the source, switch sources or start a new chat. For API calls, open the [interactive API docs](http://127.0.0.1:8000/docs). In a second terminal run

```sh
curl -X POST http://127.0.0.1:8000/sync-drive
curl http://127.0.0.1:8000/ask -H 'Content-Type: application/json' \
  -d '{"query":"What is our refund policy?","folder":"Policies","k":3}'
```

Only query is required. Optional filters include an exact file_name and a folder path relative to the root. k ranges from 1 to 6. Responses contain answer, sources and evidence with document IDs, paths, page numbers and passages. DOCX and text use logical page 1. GET /health reports the active connector and document count.

## Choose your source

At [Nimbus](http://127.0.0.1:8000/), paste a Google Drive folder, shared file or Google Docs link and select **Connect Google Drive**. Alternatively select **Use local files** to index the server's LOCAL_DIR, which defaults to the sample documents. Only local mode displays sample questions. **Switch source** clears the current answer and question history.

| Source | One-time setup |
| --- | --- |
| Public Google Doc or downloadable PDF, DOCX or TXT | Paste the normal sharing link. Google must permit anonymous download. Login pages and download confirmation screens cannot be indexed. |
| Public Drive folder | Enable the Drive API in Google Cloud and set GOOGLE_DRIVE_API_KEY in the server environment to a key restricted to that API, or use the service account below. |
| Private folder, file or Google Doc | Configure a service account and grant its email Viewer access to the selected item. A link by itself cannot grant private access. |

### Private Google Drive setup

1. Enable Google Drive API in your Google Cloud project. Create a service account, keep the JSON key outside the checkout and share the intended file or folder with the service account email as Viewer. Leave private documents restricted.
2. In the server shell set `export GOOGLE_APPLICATION_CREDENTIALS=/absolute/path/to/service-account.json` and restart Uvicorn. This credential takes precedence over an API key. No folder ID is needed for the browser.
3. Copy the link from the Drive sharing dialog or Google Docs address bar. Paste it into the start page. The app only reads Google documents. Native Docs export as DOCX to preserve tables.

### Conversation

The chat view uses `/#chat`. Browser Back returns to the picker and Forward restores the thread in the same tab. The URL contains no document link, token or transcript. Choose **New chat** for a fresh question. Each answer keeps its own expandable citations.

For API follow-ups send `"follow_up": true` with the same X-Context header. Nimbus uses the previous resolved question to interpret short follow-ups and retrieves evidence again. Try “How many earned leaves does an intern get?” followed by “What about full-time employees?” and “And sick leave?”. The visible transcript is longer than the bounded context sent to retrieval. Ambiguous questions may need restating. A few common attempts to override policy are flagged explicitly. This pattern detection cannot catch every injection.

### Refresh after edits

Save changes in Google Docs or Drive, then press **Refresh context**. Wait for the updated count and ask again, or type a new question. Open a citation to inspect the passage and follow its Drive link. Refresh replaces earlier evidence and removes deleted files. A failed refresh pauses questions until the next successful sync. There is no background polling. Individually linked public documents without credentials are downloaded again to compare content hashes.

For a sample run follow the [fixture guide](nimbus_sample_data/README.txt), then the [sync scenario](nimbus_sample_data/sync_changes/INSTRUCTIONS.txt). The refund window should change from 14 to 10 days, the security citation should change name and deleted leave information should disappear.

### API clients

POST /connect with `{"source":"gdrive","link":"https://drive.google.com/drive/folders/FOLDER_ID"}` or `{"source":"local"}`. Send the returned context value as the X-Context header on POST /ask, POST /sync-drive and DELETE /connect. The last operation releases the selection. Use one Uvicorn worker. Linked Drive indexes live in memory and the server retains up to 16 selections. Restarting clears them. Reloading the page returns to source selection. The app assumes a trusted single user with access to every source configured on the server.

Calls without X-Context retain the original API behavior. They use LOCAL_DIR unless DRIVE_FOLDER_ID is set with service account credentials. GET /health reports that default source.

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

Exact Word table lookups turn the selected values into sentences and keep the underlying fields in the evidence to avoid mixing nearby numbers. The test suite uses fake vectors and a fake generator for repeatability. The sample runner uses the configured Ollama models.

## Repeatable evaluation

See the [before-and-after test report](evaluation/REPORT.md) for example failures, fixes and remaining limitations.

Use an isolated local Nimbus server with the original sample directory. Keep real company files out of test logs. The timed run uses Ollama and asks one question at a time. Run the following from the repository root.

```sh
python -m pytest -q
python evaluation/run.py --seconds 600 --interval 3.9 > sample-results.jsonl
```

Omit both timing options to run the entire [prompt list](evaluation/prompts.txt) once. Each line beginning with `+` continues the previous topic. The script creates and releases its own local context. JSON lines hold elapsed time, prompt, answer, sources and latency. Standard error lists questions that missed a keyword or abstention check. These checks can miss incorrect reasoning, negation and irrelevant citations. Read the answers before drawing conclusions.

The sample travel table has an explicit schema reader. It looks up grade and tier in matching pages, checks for conflicting values and asks for missing coordinates. Simple policy comparisons recognize specific wording and read amounts from evidence. Other layouts and paraphrases still depend on retrieval and the language model. Explicit source questions such as “According to the supplier email, when are deliveries?” use the indexed file title. Additional qualifiers and missing-detail checks reduce unsupported claims but may abstain on valid questions.
