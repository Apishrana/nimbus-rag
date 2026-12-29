import shutil
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest
from fastapi.testclient import TestClient

from api.main import app, selected
from connectors.source import DOC, FOLDER, WORD, Drive, Local
from search.index import Index

DATA = Path("nimbus_sample_data")


class Fake:
    model = "test"

    def embed(self, texts):
        return [[1, 0] for t in texts]

    def query(self, q):
        return [0.6, 0.8]

    def answer(self, q, context):
        return context


def test_incremental(tmp_path):
    root = tmp_path / "docs"
    root.mkdir()
    old = root / "original.txt"
    old.write_text("Laptop procedure")
    remove = root / "remove.txt"
    remove.write_text("leave policy")
    refund = root / "Refund.pdf"
    shutil.copyfile(DATA / "drive_upload/Policies/Refund_Policy.pdf", refund)
    index = Index(Local(root), Fake(), tmp_path / "state")
    assert index.sync()["indexed"] == 3
    assert "14 days" in index.ask("refund")["answer"]
    assert index.sync()["unchanged"] == 3
    old.rename(root / "new.txt")
    remove.unlink()
    shutil.copyfile(DATA / "sync_changes/Refund_Policy.pdf", refund)
    result = index.sync()
    assert result["deleted"] == result["indexed"] == result["reused"] == 1
    assert "10 days" in index.ask("refund")["answer"]
    assert index.ask("laptop")["sources"] == ["new.txt"]
    assert not index.ask("leave")["sources"]
    assert Index(Local(root), Fake(), tmp_path / "state").docs == index.docs
    index.source.files = Mock(side_effect=RuntimeError)
    with pytest.raises(RuntimeError):
        index.sync()
    assert len(index.docs) == 2


def test_api(tmp_path):
    index = Index(Local(DATA / "drive_upload"), Fake(), tmp_path / "state")
    app.dependency_overrides[selected] = lambda: index
    try:
        client = TestClient(app)
        res = client.post("/sync-drive").json()
        assert res["documents"] == 9
        assert {x["reason"] for x in res["skipped"]} == {
            "unsupported",
            "parse_error",
            "empty",
            "encrypted",
        }
        assert client.post("/ask", json={"query": "  "}).status_code == 422

        def ask(q, **kw):
            return client.post("/ask", json=dict(query=q, **kw)).json()

        assert "45 days" in ask("Kaveri")["answer"]
        assert "Intern" in ask("intern", folder="HR")["answer"]
        assert not ask("intern", folder="Policies")["sources"]
        assert not ask("salary")["sources"]
        assert "365" not in ask("deliveries")["answer"]
        assert "Café" in ask("visitors")["answer"]
    finally:
        app.dependency_overrides.clear()


def test_drive():
    session = MagicMock()

    def item(name, mime):
        return dict(name=name, id=name, mimeType=mime, version="1")

    session.get.return_value.json.side_effect = [
        dict(
            files=[item("HR", FOLDER), item("Restricted", FOLDER)], nextPageToken="next"
        ),
        dict(files=[item("notice", "text/plain")]),
        dict(files=[item("leave", DOC)]),
    ]
    drive = Drive("root", session)
    a, b = list(drive.files())
    assert [a.path, b.path] == ["notice", "HR/leave"]
    assert session.get.call_args_list[1].kwargs["params"]["pageToken"] == "next"
    session.get.return_value.__enter__.return_value.iter_content.return_value = [
        b"contents"
    ]
    assert drive.read(b) == b"contents"
    assert session.get.call_args.args[0].endswith("/leave/export")
    assert session.get.call_args.kwargs["params"] == {"mimeType": WORD}
    drive.read(a)
    assert session.get.call_args.kwargs["params"]["alt"] == "media"


def test_table_column(tmp_path):
    index = Index(Local(DATA / "drive_upload/HR"), Fake(), tmp_path / "state")
    index.sync()
    answer = index.ask("How many earned leaves does an intern get?")["answer"]
    assert answer == "As an intern, you’re entitled to 6 days of earned leave."
    assert (
        index.ask("intern sick and casual leave")["answer"]
        == "As an intern, you’re entitled to 4 days of casual leave and 4 days of sick leave."
    )
    assert (
        "Contract employees are entitled to 12 days of earned leave."
        in index.ask("Compare intern and contract earned leave")["answer"]
    )
    assert "Earned: 6" in index.ask("intern earned leave")["evidence"][0]["chunk_text"]


def test_home():
    response = TestClient(app).get("/")
    assert response.status_code == 200
    assert "Ask your documents" in response.text
