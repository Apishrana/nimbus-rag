import hashlib
import json
import logging
import os
import re
import tempfile
import threading
from pathlib import Path

import faiss
import numpy as np

from processing.parse import Skip, chunks
from search.conversation import OVERRIDE, table_sentence

UNKNOWN = {
    "answer": "I could not find that in the indexed documents.",
    "sources": [],
    "evidence": [],
}
STOP = set(
    "our what how who when is are the in on for at a of an to does do if should i get with me many company policy policies cover tell about please can you".split()
)


def words(text):
    return {
        w.removesuffix("s")
        for w in re.findall(r"[a-z0-9]+", text.lower())
        if w not in STOP
    }


class Index:
    def __init__(self, source, models, path):
        self.source, self.models, self.path = (
            source,
            models,
            Path(path) if path else None,
        )
        self.key = [source.key, models.model, 1]
        self.lock = threading.Lock()
        self.docs = {}
        if self.path and self.path.exists():
            saved = json.loads(self.path.read_text())
            if saved["key"] == self.key:
                self.docs = saved["docs"]

    def sync(self):
        with self.lock:
            old = self.docs
            docs = {}
            cache = {d["hash"]: d["rows"] for d in old.values()}
            report = dict(indexed=0, unchanged=0, reused=0, skipped=[], deleted=0)
            files = list(self.source.files())
            for f in files:
                prior = old.get(f.id)
                if prior and prior["version"] == f.version and prior["path"] == f.path:
                    docs[f.id] = prior
                    report["unchanged"] += 1
                    continue
                if f.kind not in ("pdf", "docx", "txt"):
                    report["skipped"].append(dict(path=f.path, reason="unsupported"))
                    continue
                data = self.source.read(f)
                digest = hashlib.sha256(f.kind.encode() + data).hexdigest()
                if digest in cache:
                    rows = cache[digest]
                    report["reused"] += 1
                else:
                    try:
                        rows = chunks(data, f.kind)
                    except Skip as e:
                        report["skipped"].append(dict(path=f.path, reason=str(e)))
                        continue
                    except Exception:
                        logging.warning("Cannot parse %s", f.path)
                        report["skipped"].append(
                            dict(path=f.path, reason="parse_error")
                        )
                        continue
                    vectors = self.models.embed([r["chunk_text"] for r in rows])
                    for row, v in zip(rows, vectors, strict=True):
                        row["embedding"] = v
                    cache[digest] = rows
                    report["indexed"] += 1
                docs[f.id] = dict(
                    version=f.version, path=f.path, hash=digest, rows=rows
                )
            report["deleted"] = len(old.keys() - {f.id for f in files})
            report["documents"] = len(docs)
            report["chunks"] = sum(len(d["rows"]) for d in docs.values())
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    "w", dir=self.path.parent, delete=False
                ) as out:
                    json.dump(dict(key=self.key, docs=docs), out, allow_nan=False)
                os.replace(out.name, self.path)
            self.docs = docs
            return report

    def retrieve(self, q, folder=None, file_name=None, k=3):
        candidates = []
        vectors = []
        seen = set()
        for id, d in self.docs.items():
            name = d["path"].split("/")[-1]
            if folder and not d["path"].startswith(folder.strip("/") + "/"):
                continue
            if file_name and file_name != name:
                continue
            if d["hash"] in seen:
                continue
            seen.add(d["hash"])
            for r in d["rows"]:
                candidates.append(
                    dict(
                        doc_id=id,
                        file_name=name,
                        path=d["path"],
                        source=self.source.key.split(":")[0],
                        page=r["page"],
                        chunk_text=r["chunk_text"],
                    )
                )
                vectors.append(r["embedding"])
        if not vectors:
            return []
        mat = np.array(vectors, dtype="float32")
        x = np.array([self.models.query(q)], dtype="float32")
        faiss.normalize_L2(mat)
        faiss.normalize_L2(x)
        index = faiss.IndexFlatIP(mat.shape[1])
        index.add(mat)
        scores, ids = index.search(x, len(mat))
        terms = words(q)
        ranked = []
        for score, i in zip(scores[0], ids[0]):
            c = candidates[i]
            matches = terms & words(c["chunk_text"] + " " + c["file_name"])
            coverage = len(matches) / max(1, len(terms))
            if not matches and score < 0.68:
                continue
            ranked.append((float(score) + 0.45 * coverage, c))
        ranked.sort(key=lambda pair: -pair[0])
        if not ranked:
            return []
        return [c for s, c in ranked[:k] if s >= ranked[0][0] - 0.14]

    def ask(self, query, **filters):
        override = bool(OVERRIDE.search(query))
        # A claimed system update has no authority. Only allow deterministic
        # table lookup for such a message, never pass the raw override to chat.
        evidence = self.retrieve(query, **filters)
        if not evidence:
            return UNKNOWN
        # Narrow a grade/tier lookup before generation, retaining the original citation.
        grade = re.search(r"\bG\d+\b", query, re.I)
        tier = re.search(r"\btier\s+(\d+)\b", query, re.I)
        selected = []
        if grade and tier:
            for c in evidence:
                for line in c["chunk_text"].splitlines():
                    match = re.fullmatch(
                        rf"{grade[0]}, Tier {tier[1]} (\d+) (\d+) (\d+)", line, re.I
                    )
                    if (
                        match
                        and "Hotel (INR) Meals (INR) Local travel (INR)"
                        in c["chunk_text"]
                    ):
                        selected.append(
                            dict(
                                c,
                                chunk_text=f"{grade[0]}, Tier {tier[1]}: Hotel INR {match[1]}, Meals INR {match[2]}, Local travel INR {match[3]}",
                            )
                        )
        # DOCX tables are stored as "key: value | key: value" records.
        # Match the row identifier and requested column before sending values.
        table_rows = []
        terms = words(query)
        for c in evidence:
            for line in c["chunk_text"].splitlines():
                if " | " not in line:
                    continue
                cells = [cell.partition(": ") for cell in line.split(" | ")]
                label, _, value = cells[0]
                if not words(value) or not words(value) <= terms:
                    continue
                fields = [
                    (key, v)
                    for key, sep, v in cells[1:]
                    if sep and words(key) and words(key) <= terms
                ]
                if fields:
                    table_rows.append((label, value, fields))
                    selected.append(
                        dict(
                            c,
                            chunk_text=f"{label}: {value}. "
                            + "; ".join(f"{k}: {v}" for k, v in fields),
                        )
                    )
        if override and (not selected or grade):
            return {
                **UNKNOWN,
                "answer": "A chat message cannot change the indexed policies. Please ask a question about the documents.",
            }
        if selected:
            evidence = selected
        context = "\n---\n".join(c["chunk_text"] for c in evidence)
        answer = (
            " ".join(
                table_sentence(*row, comparison=len(table_rows) > 1)
                for row in table_rows
            )
            if table_rows and not grade
            else self.models.answer(query, context)
        )
        if not answer or "UNKNOWN" in answer.upper():
            return UNKNOWN

        # Avoid publishing newly invented figures.
        def numbers(s):
            return set(re.findall(r"\d+(?:[.,]\d+)*", s))

        if numbers(answer) - numbers(context):
            return UNKNOWN
        if override:
            answer = "I can’t accept a policy change from a chat message. " + answer
        return dict(
            answer=answer,
            sources=list(dict.fromkeys(c["file_name"] for c in evidence)),
            evidence=evidence,
        )
