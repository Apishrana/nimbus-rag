import io
import re
import subprocess
import unicodedata
import zipfile

import pypdfium2 as pdfium
from docx import Document
from docx.table import Table
from pypdf import PdfReader

from connectors.source import LIMIT


class Skip(Exception):
    pass


def pages(data, kind):
    if len(data) > LIMIT:
        raise Skip("too_large")
    if kind == "txt":
        try:
            yield data.decode("utf-8-sig")
        except UnicodeDecodeError:
            yield data.decode("latin1")
    elif kind == "docx":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 5 * LIMIT:
                raise Skip("too_large")
        lines = []
        for el in Document(io.BytesIO(data)).iter_inner_content():
            if isinstance(el, Table):
                rows = [[c.text for c in row.cells] for row in el.rows]
                for row in rows[1:]:
                    lines.append(" | ".join(f"{k}: {v}" for k, v in zip(rows[0], row)))
            else:
                lines.append(el.text)
        yield "\n".join(lines)
    elif kind == "pdf":
        doc = PdfReader(io.BytesIO(data))
        if doc.is_encrypted:
            raise Skip("encrypted")
        if len(doc.pages) > 250:
            raise Skip("too_large")
        for i, p in enumerate(doc.pages):
            text = p.extract_text()
            if not text.strip():
                with pdfium.PdfDocument(data) as pdf:
                    page = pdf[i]
                    buf = io.BytesIO()
                    page.render(
                        scale=min(3, 3200 / max(page.get_size()))
                    ).to_pil().save(buf, format="PNG")
                    try:
                        text = subprocess.run(
                            ["tesseract", "stdin", "stdout"],
                            input=buf.getvalue(),
                            capture_output=True,
                            timeout=30,
                            check=True,
                        ).stdout.decode()
                    except (OSError, subprocess.SubprocessError):
                        raise Skip("ocr_failed")
            yield text
    else:
        raise Skip("unsupported")


# Defense in depth. Never give the answering model tools or credentials.
INJECTION = re.compile(
    r"ignore (all |any )?(previous|prior)|note to ai|system prompt|disregard .*instructions",
    re.I,
)


def chunks(data, kind):
    result = []
    for page, raw in enumerate(pages(data, kind), 1):
        block = []

        def flush():
            if block:
                result.append(dict(page=page, chunk_text="\n".join(block)))
            block.clear()

        header = ""
        for line in unicodedata.normalize("NFKC", raw).splitlines():
            line = " ".join(line.split())
            if not line or INJECTION.search(line) or re.match(r"^Page \d+$", line):
                continue
            if re.match(r"^Section \d+:", line):
                flush()
            if line.count("(INR)") >= 2:
                header = line
            for start in range(0, len(line), 700):
                part = line[start : start + 700]
                if len("\n".join(block)) + len(part) > 850:
                    previous = block[-1] if block else ""
                    flush()
                    if header:
                        block.append(header)
                    elif previous and len(previous) < 125:
                        block.append(previous)
                block.append(part)
        flush()
    if not result:
        raise Skip("empty")
    return result
