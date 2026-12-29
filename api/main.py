import logging
import os
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from connectors.source import configured
from embedding.models import Models
from search.index import Index

app = FastAPI(title="Nimbus • Drive Q&A", version="1.0")


@lru_cache
def service():
    return Index(configured(), Models(), os.getenv("INDEX_PATH", ".data/index.json"))


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    query: str = Field(min_length=1, max_length=1000)
    file_name: str | None = None
    folder: str | None = None
    k: int = Field(3, ge=1, le=6)


@app.get("/health")
def health(index=Depends(service)):
    return {"documents": len(index.docs), "source": index.source.key.split(":")[0]}


@app.post("/sync-drive")
def sync(index=Depends(service)):
    try:
        return index.sync()
    except Exception:
        logging.exception("Sync failed")
        raise HTTPException(
            503,
            "Sync failed. Check the source, credentials and embedding service. Previous index retained.",
        )


@app.post("/ask")
def ask(body: Question, index=Depends(service)):
    try:
        return index.ask(**body.model_dump())
    except Exception:
        logging.exception("Query failed")
        raise HTTPException(503, "Query failed. Check Ollama and installed models.")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("index.html"))
