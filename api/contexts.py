"""Short-lived selections for the browser. Legacy API clients use the default index."""

import os
import secrets
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
from threading import Lock

import requests
from fastapi import HTTPException

from connectors.links import LinkError, from_link
from connectors.source import Local, configured
from embedding.models import Models
from search.index import Index


@lru_cache
def service():
    return Index(configured(), Models(), os.getenv("INDEX_PATH", ".data/index.json"))


@lru_cache
def local_index():
    if not os.getenv("DRIVE_FOLDER_ID"):
        return service()
    return Index(
        Local(os.getenv("LOCAL_DIR", "nimbus_sample_data/drive_upload")), Models(), None
    )


@dataclass
class Context:
    index: Index
    ready: bool = False
    previous: str = ""


contexts = OrderedDict()
lock = Lock()


def remember(ctx):
    token = secrets.token_urlsafe(32)
    with lock:
        contexts[token] = ctx
        if len(contexts) > 16:
            contexts.popitem(last=False)
    return token


def lookup(token):
    with lock:
        if token not in contexts:
            raise HTTPException(409, "This source expired. Choose your source again.")
        contexts.move_to_end(token)
        return contexts[token]


def refresh(ctx):
    ctx.ready = False
    ctx.previous = ""
    report = ctx.index.sync()
    ctx.ready = True
    source = ctx.index.source
    return dict(
        **report,
        source=source.key.split(":")[0],
        name=getattr(source, "name", "Local files"),
    )


def connect(link):
    index = (
        Index(from_link(link), Models(), None) if link is not None else local_index()
    )
    ctx = Context(index)
    return dict(**refresh(ctx), context=remember(ctx))


def handle_sync(action, *args):
    try:
        return action(*args)
    except LinkError as e:
        raise HTTPException(422, str(e)) from e
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code in (401, 403, 404):
            raise HTTPException(
                403,
                "Google denied access. Check the link and Viewer permissions for the configured account.",
            ) from e
        raise HTTPException(
            502, "Google Drive could not complete the request. Retry the sync."
        ) from e
    except requests.RequestException as e:
        raise HTTPException(
            502, "Could not reach Google Drive. Check your connection."
        ) from e
    except Exception as e:
        raise HTTPException(
            503,
            "Sync failed. Check the source, Google credentials and local Ollama embedding service.",
        ) from e
