"""Resolve share links to Google IDs. Never send requests to user-provided hosts."""

import hashlib
import os
import re
from urllib.parse import parse_qs, urlsplit

import requests

from connectors.source import DOC, FOLDER, KINDS, LIMIT, Drive, File, excluded


class LinkError(ValueError):
    pass


def parse_link(link):
    error = LinkError("Paste a Google Drive folder, file or Google Docs HTTPS link.")
    try:
        url = urlsplit(link.strip())
    except ValueError:
        raise error from None
    if url.scheme != "https":
        raise error
    query = parse_qs(url.query)
    host = url.netloc.lower()
    path = re.sub(r"/u/\d+/", "/", url.path).rstrip("/")
    kind, identifier = "", ""
    if host == "docs.google.com":
        match = re.fullmatch(
            r"/document/d/([^/]+)(?:/(?:edit|view|preview|copy))?", path
        )
        if match:
            kind, identifier = "doc", match[1]
    elif host == "drive.google.com":
        match = re.fullmatch(r"/(?:drive/)?folders/([^/]+)", path)
        file = re.fullmatch(r"/file/d/([^/]+)(?:/(?:view|edit|preview))?", path)
        if match:
            kind, identifier = "folder", match[1]
        elif file:
            kind, identifier = "file", file[1]
        elif path in ("/open", "/uc"):
            kind, identifier = "file", query.get("id", [""])[0]
    key = query.get("resourcekey", [""])[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", identifier) or not re.fullmatch(
        r"[A-Za-z0-9_-]{0,200}", key
    ):
        raise error
    return kind, identifier, key


class LinkedDrive(Drive):
    """Check the selected root on every sync, including single-file shares."""

    def __init__(self, link):
        kind, root, key = parse_link(link)
        session = None
        if not os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
            api_key = os.getenv("GOOGLE_DRIVE_API_KEY")
            if not api_key:
                raise LinkError(
                    "Folder access requires a Drive API key for public folders or a configured service account for private folders."
                )
            session = requests.Session()
            session.headers["X-Goog-Api-Key"] = api_key
        super().__init__(root, session)
        if key:
            self.session.headers["X-Goog-Drive-Resource-Keys"] = root + "/" + key
        self.name = "Google Drive"

    def files(self):
        r = self.session.get(
            self.url + "/" + self.root,
            params=dict(
                supportsAllDrives=True,
                fields="id,name,mimeType,version,modifiedTime,trashed",
            ),
            timeout=30,
        )
        r.raise_for_status()
        item = r.json()
        self.name = item["name"]
        if item.get("trashed") or excluded(self.name):
            return
        mime = item["mimeType"]
        if mime == FOLDER:
            yield from super().files()
        elif mime in KINDS:
            yield File(
                self.root,
                self.name,
                str(item.get("version") or item["modifiedTime"]),
                KINDS[mime],
                mime == DOC,
            )
        else:
            raise LinkError(
                "Choose a folder, Google Doc, PDF, DOCX or plain text file."
            )


class PublicFile:
    """Read one anonymously downloadable file and fingerprint its actual bytes."""

    def __init__(self, kind, root, key):
        self.root = root
        self.key = "gdrive:" + root
        self.params = {"resourcekey": key} if key else {}
        if kind == "doc":
            self.url = f"https://docs.google.com/document/d/{root}/export"
            self.params["format"] = "docx"
        else:
            self.url = "https://drive.usercontent.google.com/download"
            self.params.update(id=root, export="download")

    def files(self):
        with requests.get(self.url, params=self.params, stream=True, timeout=45) as r:
            r.raise_for_status()
            mime = r.headers.get("Content-Type", "").split(";")[0].lower()
            disp = r.headers.get("Content-Disposition", "")
            match = re.search(r'filename="([^"]+)"', disp)
            name = match[1].split("/")[-1] if match else ""
            kind = KINDS.get(mime)
            if mime == "application/octet-stream":
                kind = name.rsplit(".", 1)[-1].lower()
            if kind not in ("txt", "pdf", "docx") or mime == "text/html":
                raise LinkError(
                    "Google did not return a downloadable document. Check sharing permissions or configure a Drive service account."
                )
            self.name = name or "Google document." + kind
            data = bytearray()
            for block in r.iter_content(65536):
                data.extend(block)
                if len(data) > LIMIT:
                    raise LinkError("This file exceeds the 20 MiB limit.")
        self.data = bytes(data)
        yield File(self.root, self.name, hashlib.sha256(data).hexdigest(), kind)

    def read(self, file):
        return self.data


def from_link(link):
    kind, root, key = parse_link(link)
    if kind != "folder" and not (
        os.getenv("GOOGLE_APPLICATION_CREDENTIALS") or os.getenv("GOOGLE_DRIVE_API_KEY")
    ):
        return PublicFile(kind, root, key)
    return LinkedDrive(link)
