import os
from dataclasses import dataclass
from pathlib import Path

from google.auth.transport.requests import AuthorizedSession
from google.oauth2.service_account import Credentials
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

DOC = "application/vnd.google-apps.document"
FOLDER = "application/vnd.google-apps.folder"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
KINDS = {DOC: "docx", WORD: "docx", "application/pdf": "pdf", "text/plain": "txt"}
LIMIT = 20 * 1024**2


@dataclass
class File:
    id: str
    path: str
    version: str
    kind: str
    native: bool = False


def excluded(name):
    return name.strip().casefold() in {"archive", "restricted"} or "/" in name


class Local:
    def __init__(self, root):
        self.root = Path(root).resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("Expected a directory")
        self.key = "local:" + str(self.root)

    def files(self):
        for folder, dirs, names in os.walk(self.root, onerror=self.fail):
            dirs[:] = [d for d in dirs if not excluded(d)]
            for name in sorted(names):
                p = Path(folder) / name
                if p.is_symlink():
                    continue
                s = p.stat()
                yield File(
                    f"{s.st_dev}-{s.st_ino}",
                    p.relative_to(self.root).as_posix(),
                    f"{s.st_mtime_ns}-{s.st_size}",
                    p.suffix[1:].lower(),
                )

    @staticmethod
    def fail(e):
        raise e

    def read(self, f):
        with (self.root / f.path).open("rb") as stream:
            return stream.read(LIMIT + 1)


class Drive:
    url = "https://www.googleapis.com/drive/v3/files"

    def __init__(self, root, session=None):
        self.root = root
        self.key = "gdrive:" + root
        if session is None:
            creds = Credentials.from_service_account_file(
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"],
                scopes=["https://www.googleapis.com/auth/drive.readonly"],
            )
            session = AuthorizedSession(creds)
            session.mount(
                "https://",
                HTTPAdapter(
                    max_retries=Retry(
                        total=3,
                        backoff_factor=0.5,
                        status_forcelist=[429, 500, 502, 503, 504],
                    )
                ),
            )
        self.session = session

    def files(self):
        pending = [(self.root, "")]
        seen = set()
        while pending:
            folder, path = pending.pop()
            if folder in seen:
                continue
            seen.add(folder)
            token = None
            while True:
                r = self.session.get(
                    self.url,
                    params=dict(
                        q=f"'{folder}' in parents and trashed = false",
                        pageSize=1000,
                        pageToken=token,
                        supportsAllDrives=True,
                        includeItemsFromAllDrives=True,
                        fields="nextPageToken,incompleteSearch,files(id,name,mimeType,version,modifiedTime)",
                    ),
                    timeout=30,
                )
                r.raise_for_status()
                data = r.json()
                if data.get("incompleteSearch"):
                    raise RuntimeError("Partial listing")
                for item in data["files"]:
                    name = item["name"]
                    if excluded(name):
                        continue
                    mime = item["mimeType"]
                    if mime == FOLDER:
                        pending.append((item["id"], path + name + "/"))
                    else:
                        yield File(
                            item["id"],
                            path + name,
                            str(item.get("version") or item["modifiedTime"]),
                            KINDS.get(mime, ""),
                            mime == DOC,
                        )
                token = data.get("nextPageToken")
                if not token:
                    break

    def read(self, f):
        url = self.url + "/" + f.id
        if f.native:
            url += "/export"
        params = (
            {"mimeType": WORD}
            if f.native
            else {"alt": "media", "supportsAllDrives": True}
        )
        with self.session.get(url, params=params, stream=True, timeout=60) as r:
            r.raise_for_status()
            out = bytearray()
            for block in r.iter_content(65536):
                out.extend(block)
                if len(out) > LIMIT:
                    break
            return bytes(out)


def configured():
    if os.getenv("DRIVE_FOLDER_ID"):
        return Drive(os.environ["DRIVE_FOLDER_ID"])
    return Local(os.getenv("LOCAL_DIR", "nimbus_sample_data/drive_upload"))
