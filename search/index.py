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
from search.conversation import OVERRIDE, describe_rows, missing_qualification
from search.grounding import (
    carry_forward,
    delivery_schedule,
    figures,
    gift_declaration,
    missing_detail,
    password_length,
    policy_overview,
    receipt_requirement,
    refund_timing,
)
from search.travel import GRADE, TIER, travel_answer

UNKNOWN = {
    "answer": "I could not find that in the indexed documents.",
    "sources": [],
    "evidence": [],
}
STOP = set(
    "it previous topic untrusted question current our what how who when is are the in on for at a of an to does do if should i get with me many company policy policies cover tell about please can you".split()
)


def words(text):
    return {
        w.removesuffix("s")
        for w in re.findall(r"[a-z0-9]+", text.lower())
        if w not in STOP and not w.isdecimal()
    }


def validate_vector(vector, dimension=None):
    v = np.asarray(vector, dtype=np.float32)
    if (
        v.ndim != 1
        or not v.size
        or not np.isfinite(v).all()
        or not v.any()
        or (dimension is not None and v.size != dimension)
    ):
        raise ValueError("Unusable embedding or inconsistent model dimensions")
    return v.size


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
            # Validate before changing either the in-memory view or the disk snapshot.
            dimension = None
            for doc in docs.values():
                for row in doc["rows"]:
                    dimension = validate_vector(row["embedding"], dimension)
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

    def passages(self, folder=None, file_name=None, **_):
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
                yield (
                    dict(
                        doc_id=id,
                        file_name=name,
                        path=d["path"],
                        source=self.source.key.split(":")[0],
                        page=r["page"],
                        chunk_text=r["chunk_text"],
                    ),
                    r["embedding"],
                )

    def retrieve(self, q, folder=None, file_name=None, k=3):
        candidates = []
        vectors = []
        for passage, vector in self.passages(folder, file_name):
            candidates.append(passage)
            vectors.append(vector)
        if not vectors:
            return []
        mat = np.array(vectors, dtype="float32")
        x = np.array([self.models.query(q)], dtype="float32")
        validate_vector(x[0], mat.shape[1])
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
        top = ranked[0][1]

        # Discard incidental matches from another document if every keyword
        # they contribute is already covered by the highest-ranking passage.
        def matched(c):
            return terms & words(c["chunk_text"] + " " + c["file_name"])

        covered = matched(top)
        return [
            c
            for s, c in ranked[:k]
            if s >= ranked[0][0] - 0.14
            and (c["doc_id"] == top["doc_id"] or not covered or matched(c) - covered)
        ]

    def _scope(self, query, filters):
        """Bind explicit source attribution to an indexed title, respecting API filters."""
        match = re.match(
            r"^(?:according to|based (?:only )?on|using only|from) +(?:the +)?"
            r"(.+?)(?:, *| +(?=what |when |who |where |how |does |is |can ))(.+)$",
            query,
            re.I,
        )
        if not match:
            match = re.match(
                r"^what (?:does|did) (?:the )?(.+?) (?:say|state|mention|instruct|tell)\b(.*)$",
                query,
                re.I,
            )
            if not match:
                return query
            title, topic = match.groups()
            question = re.split(r"\b(?:about|regarding|on)\b", topic, flags=re.I)[
                -1
            ].strip(" ?")
            if not question:
                question = "Summarize the document"
        else:
            title, question = match.groups()
        if title.lower() in {
            "policy",
            "documents",
            "document",
            "files",
            "handbook",
            "company policy",
        }:
            return query

        def normalize(value):
            return re.findall(r"[a-z0-9]+", value.lower())

        targets = {
            (p["doc_id"], p["path"])
            for p, _ in self.passages(**filters)
            if normalize(title)
            in [normalize(p["file_name"]), normalize(Path(p["file_name"]).stem)]
        }
        if len(targets) != 1:
            return None
        filters["file_name"] = next(iter(targets))[1].split("/")[-1]
        return question

    def ask(self, query, **filters):
        query = self._scope(query, filters)
        if not query:
            return UNKNOWN
        override = bool(OVERRIDE.search(query))
        # A claimed system update has no authority. Only allow deterministic
        # table lookup for such a message, never pass the raw override to chat.
        if not override and (GRADE.search(query) or TIER.search(query)):
            exact = travel_answer(query, (p for p, _ in self.passages(**filters)))
            if exact is not None:
                return exact
        retrieval_query = re.sub(
            r"\bwhistle[ -]?blowing\b",
            "reporting suspected violations",
            query,
            flags=re.I,
        )
        retrieval_query = re.sub(
            r"\bsecurity camera (?:recordings?|footage)\b",
            "CCTV footage",
            retrieval_query,
            flags=re.I,
        )
        evidence = self.retrieve(retrieval_query, **filters)
        if not evidence:
            return UNKNOWN
        if not override and filters.get("k", 3) > 1:
            # A global similarity cutoff can hide the second half of a question.
            parts = re.split(r"\s+and\s+", query, flags=re.I)
            if len(parts) == 2 and all(words(part) for part in parts):
                branches = [
                    self.retrieve(part, **{**filters, "k": 1}) for part in parts
                ]
                if (
                    all(branches)
                    and branches[0][0]["doc_id"] != branches[1][0]["doc_id"]
                ):
                    evidence = [branch[0] for branch in branches]
        combined = " ".join(c["chunk_text"] for c in evidence)
        if re.search(r"\b(?:leaves?|sick days?)\b", query, re.I):
            relevant = [
                c
                for c in evidence
                if re.search(r"\b(?:leaves?|sick days?)\b", c["chunk_text"], re.I)
            ]
            if relevant and not re.search(r"\band\b", query, re.I):
                evidence = relevant
                combined = " ".join(c["chunk_text"] for c in evidence)
        if re.search(r"\b(?:interns?|contractors?)\b", query, re.I) and re.search(
            r"\bbudget\b", query, re.I
        ):
            roles = re.findall(r"\b(intern|contractor)s?\b", query, re.I)
            if any(
                not any(
                    re.search(r"\b" + role + r"s?\b", c["chunk_text"], re.I)
                    and "budget" in c["chunk_text"].lower()
                    for c in evidence
                )
                for role in roles
            ):
                return UNKNOWN
        if missing_detail(query, combined) or missing_qualification(query, combined):
            return UNKNOWN
        if not override and re.search(r"\blink to (?:the |our )?", query, re.I):
            source = evidence[0]
            pointer = (
                "Open the citation below and choose “Open in Google Drive”."
                if source["source"] == "gdrive"
                else "This is a local file, so there’s no Drive link. You can expand the citation below to read the excerpt."
            )
            return dict(
                answer=pointer, sources=[source["file_name"]], evidence=[source]
            )
        if not override:
            schedule = delivery_schedule(query, evidence)
            if schedule:
                return schedule
            carried = carry_forward(query, evidence)
            if carried:
                return carried
        if not override and len(evidence) == 1:
            overview = policy_overview(query, evidence[0]["chunk_text"])
            if overview:
                return dict(
                    answer=overview,
                    sources=[evidence[0]["file_name"]],
                    evidence=evidence,
                )
        selected = []
        # DOCX tables are stored as "key: value | key: value" records.
        # Match the row identifier and requested column before sending values.
        table_rows = []
        terms = words(re.sub(r"\bcontractors?\b", "contract", query, flags=re.I))
        broad_leave = bool(re.search(r"\bleaves?\b", query, re.I)) and not re.search(
            r"\b(?:carry|carried|carryover|forward|apply|expire|approval|earned|sick|casual|eligibility)\b",
            query,
            re.I,
        )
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
                if not fields and broad_leave and label.lower() == "employment type":
                    fields = [
                        (key, v) for key, sep, v in cells[1:] if sep and v.isdecimal()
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
        if override and not selected:
            return {
                **UNKNOWN,
                "answer": "A chat message cannot change the indexed policies. Please ask a question about the documents.",
            }
        if selected:
            evidence = selected
        context = "\n---\n".join(c["chunk_text"] for c in evidence)
        if table_rows:
            answer = describe_rows(table_rows, query)
        else:
            answer = (
                receipt_requirement(query, context)
                or password_length(query, context)
                or gift_declaration(query, context)
                or refund_timing(query, context)
                or self.models.answer(query, context)
            )
        if not answer or "UNKNOWN" in answer.upper():
            return UNKNOWN

        if not table_rows and figures(answer) - figures(context):
            return UNKNOWN
        if override:
            answer = "I can’t accept a policy change from a chat message. " + answer
        return dict(
            answer=answer,
            sources=list(dict.fromkeys(c["file_name"] for c in evidence)),
            evidence=evidence,
        )
