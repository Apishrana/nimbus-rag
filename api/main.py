import logging
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from api.contexts import connect, contexts, handle_sync, lock, lookup, refresh, service
from search.conversation import resolve

app = FastAPI(title="Nimbus • Drive Q&A", version="1.0")


def selected(x_context: Annotated[str | None, Header()] = None):
    if x_context is None:
        return service()
    return lookup(x_context).index


class Selection(BaseModel):
    source: Literal["local", "gdrive"]
    link: str | None = Field(None, max_length=4096)


@app.post("/connect")
def choose(body: Selection):
    if body.source == "gdrive":
        if not body.link:
            raise HTTPException(422, "Paste your Google Drive link.")
        return handle_sync(connect, body.link)
    return handle_sync(connect, None)


@app.delete("/connect")
def disconnect(x_context: str = Header()):
    with lock:
        contexts.pop(x_context, None)
    return {"disconnected": True}


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    query: str = Field(min_length=1, max_length=1000)
    file_name: str | None = None
    folder: str | None = None
    follow_up: bool = False
    k: int = Field(3, ge=1, le=6)


@app.get("/health")
def health(index=Depends(service)):
    return {"documents": len(index.docs), "source": index.source.key.split(":")[0]}


@app.post("/sync-drive")
def sync(index=Depends(selected), x_context: Annotated[str | None, Header()] = None):
    if x_context is not None:
        return handle_sync(refresh, lookup(x_context))
    try:
        return index.sync()
    except Exception:
        logging.exception("Sync failed")
        raise HTTPException(
            503,
            "Sync failed. Check the source, credentials and embedding service. Previous index retained.",
        )


@app.post("/ask")
def ask(
    body: Question,
    index=Depends(selected),
    x_context: Annotated[str | None, Header()] = None,
):
    if x_context is not None and not lookup(x_context).ready:
        raise HTTPException(
            409, "Refresh the context successfully before asking another question."
        )
    try:
        ctx = lookup(x_context) if x_context else None
        query = (
            resolve(body.query, ctx.previous) if ctx and body.follow_up else body.query
        )
        result = index.ask(query, **body.model_dump(exclude={"query", "follow_up"}))
        if ctx:
            ctx.previous = (
                query[-600:]
                if result["evidence"] or result.get("clarification")
                else ""
            )
        return result
    except Exception:
        logging.exception("Query failed")
        raise HTTPException(503, "Query failed. Check Ollama and installed models.")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(
        Path(__file__).with_name("index.html"), headers={"Cache-Control": "no-store"}
    )
