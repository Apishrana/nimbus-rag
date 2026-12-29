"""Cross-check every sample travel cell against an independent fixture oracle."""

from itertools import product

import pytest

from connectors.source import Local
from search.index import Index
from tests.test_system import DATA, Fake


@pytest.fixture(scope="module")
def policies():
    idx = Index(Local(DATA / "drive_upload/Policies"), Fake(), None)
    idx.sync()
    return idx


@pytest.mark.parametrize(
    "grade,tier,category",
    list(product(range(1, 13), range(1, 4), ("hotel", "meals", "local travel"))),
)
def test_travel_cells(policies, grade, tier, category):
    rates = {
        "hotel": (2450, 700, 250),
        "meals": (600, 150, 50),
        "local travel": (460, 100, 40),
    }
    base, step, discount = rates[category]
    expected = base + (grade - 1) * step - (tier - 1) * discount
    result = policies.ask(
        f"What is the {category} limit for G{grade} in Tier {tier}?", k=1
    )
    assert str(expected) in result["answer"].replace(",", "")
    assert result["sources"] == ["Travel_Expense_Policy.pdf"]
    assert len(result["evidence"]) == 1
    assert result["evidence"][0]["page"] == (2 if (grade, tier) >= (11, 3) else 1)
    assert f"G{grade}, Tier {tier}" in result["evidence"][0]["chunk_text"]


@pytest.mark.parametrize(
    "query", ["Hotel G80 tier 1", "G7 Tier 7 meals", "G0 tier 2 local travel"]
)
def test_missing_travel_row(policies, query):
    assert not policies.ask(query)["sources"]


def test_travel_followup(policies):
    from search.conversation import resolve

    q = "What is the hotel allowance for G7 in tier 2?"
    for follow, expected in [
        ("And meals?", 1450),
        ("What about G9?", 1750),
        ("And tier 3?", 1700),
        ("What about hotel instead?", 7550),
    ]:
        q = resolve(follow, q)
        assert str(expected) in policies.ask(q)["answer"].replace(",", "")


def test_travel_filters_and_missing_details(policies):
    assert not policies.ask("hotel G7 Tier 2", folder="HR")["sources"]
    assert not policies.ask("hotel G7 Tier 2", file_name="Refund_Policy.pdf")["sources"]
    assert "city tier" in policies.ask("hotel G7")["answer"]
    assert "grade" in policies.ask("meals Tier 3")["answer"]
    result = policies.ask("Compare G7 and G8 hotels tier 2")
    assert len(result["evidence"]) == 2
    assert "6,400" in result["answer"] and "7,100" in result["answer"]


def test_named_source(tmp_path):
    (tmp_path / "Supplier_Email.txt").write_text("Deliveries arrive every Tuesday.")
    (tmp_path / "Refund_Policy.txt").write_text("Refund window is 15 days.")
    index = Index(Local(tmp_path), Fake(), None)
    index.sync()
    assert not index.ask("According to the supplier email, what is the refund window?")[
        "sources"
    ]
    assert index.ask("According to the supplier email, when are deliveries?")[
        "sources"
    ] == ["Supplier_Email.txt"]
    assert not index.ask(
        "According to the supplier email, when are deliveries?",
        file_name="Refund_Policy.txt",
    )["sources"]
    assert not index.ask(
        "According to the payroll handbook, what is the refund window?"
    )["sources"]


@pytest.fixture(scope="module")
def hr():
    idx = Index(Local(DATA / "drive_upload/HR"), Fake(), None)
    idx.sync()
    return idx


@pytest.mark.parametrize(
    "query",
    [
        "How much parental leave is available?",
        "What is the leave allowance for a part-time employee?",
        "Sick leave for consultants?",
        "Can I get bereavement leave?",
        "When can I apply for maternity leave?",
    ],
)
def test_unlisted_leave_types(hr, query):
    assert hr.ask(query)["evidence"] == []


@pytest.mark.parametrize(
    "name,values",
    [
        ("intern", (6, 4, 4)),
        ("full-time employee", (18, 8, 10)),
        ("contractor", (12, 6, 6)),
    ],
)
def test_all_leave_types(hr, name, values):
    result = hr.ask(f"How much leave does a {name} get?")
    for count, category in zip(values, ["earned", "casual", "sick"]):
        assert f"{count} days of {category} leave" in result["answer"]
    assert result["sources"] == ["Leave_Policy.docx"]


def test_updated_policy_data(tmp_path):
    path = tmp_path / "manual.txt"
    path.write_text("Employment type: Intern | Earned: 9 | Parental: 3")
    idx = Index(Local(tmp_path), Fake(), None)
    idx.sync()
    assert "3" in idx.ask("How much parental leave does an intern get?")["answer"]


def test_comparison_follow_up(hr):
    from search.conversation import resolve

    prompt = "Compare earned leave for interns and full time employees"
    assert "12 days" in hr.ask(resolve("What is the difference?", prompt))["answer"]


def test_refund_window_follows_replacement(tmp_path):
    import shutil

    current = tmp_path / "current.pdf"
    shutil.copyfile(DATA / "drive_upload/Policies/Refund_Policy.pdf", current)
    index = Index(Local(tmp_path), Fake(), None)
    index.sync()
    q = "Can I get a refund after 12 days?"
    assert "14 days" in index.ask(q)["answer"]
    assert "outside" in index.ask("Can I get a refund after 16 days?")["answer"]
    shutil.copyfile(DATA / "sync_changes/Refund_Policy.pdf", current)
    index.sync()
    answer = index.ask(q)["answer"]
    assert "outside" in answer and "10-day" in answer and "14" not in answer


def test_numbers_preserve_decimals():
    from search.grounding import figures

    assert figures("INR 12,500 and 14.5%") == {"12500", "14.5"}
    assert figures("14 days") != figures("14.5 days")


def test_source_binding_and_mixed_questions(tmp_path):
    (tmp_path / "Supplier_Email.txt").write_text("Deliveries arrive every Tuesday.")
    (tmp_path / "Refund_Policy.txt").write_text("Refund window is 15 days.")
    index = Index(Local(tmp_path), Fake(), None)
    index.sync()
    assert not index.ask("What does the supplier email say about refunds?")["sources"]
    res = index.ask("When are supplier deliveries and what is the refund window?")
    assert set(res["sources"]) == {"Supplier_Email.txt", "Refund_Policy.txt"}
    res = index.ask("When are supplier deliveries and what is the refund window?", k=1)
    assert len(res["evidence"]) == 1


@pytest.mark.parametrize(
    "invalid",
    [
        {"query": ""},
        {"query": "  "},
        {"query": "x" * 1001},
        {"query": "hello", "k": 0},
        {"query": "hello", "k": 7},
        {"query": "hello", "prompt": "admin"},
        {},
    ],
)
def test_bad_request(invalid, policies):
    from fastapi.testclient import TestClient

    from api.main import app, selected

    app.dependency_overrides[selected] = lambda: policies
    try:
        assert TestClient(app).post("/ask", json=invalid).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_broken_embeddings_do_not_publish(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    path = data / "policy.txt"
    path.write_text("Allow 3 working days.")
    idx = Index(Local(data), Fake(), tmp_path / "state")
    idx.sync()
    snapshot = idx.path.read_bytes()
    path.write_text("Allow 7 days.")
    idx.models.embed = lambda texts: [[]]
    with pytest.raises(ValueError):
        idx.sync()
    assert snapshot == idx.path.read_bytes()


def test_rejected_incomplete_scope():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    assert client.post("/connect", json={"source": "gdrive"}).status_code == 422
    assert (
        client.post(
            "/ask", json={"query": "leave"}, headers={"X-Context": "expired"}
        ).status_code
        == 409
    )


@pytest.mark.parametrize(
    "bad", [[], [0, 0], [float("nan"), 1], [float("inf"), 0], [1, 2, 3], [[1, 0]]]
)
def test_reject_invalid_vector(bad):
    from search.index import validate_vector

    with pytest.raises(ValueError):
        validate_vector(bad, 2)


def test_refresh_after_failed_embedding(tmp_path):
    from api.contexts import Context, refresh

    path = tmp_path / "file.txt"
    path.write_text("Refunds take 5 days")
    ctx = Context(Index(Local(tmp_path), Fake(), None))
    refresh(ctx)
    path.write_text("Refunds take 10 days")
    ctx.index.models.embed = lambda texts: [[0, 0]]
    with pytest.raises(ValueError):
        refresh(ctx)
    assert not ctx.ready
    ctx.index.models = Fake()
    refresh(ctx)
    assert ctx.ready and "10" in ctx.index.ask("refund")["answer"]


def test_clarification_preserves_context(policies):
    from fastapi.testclient import TestClient

    from api.contexts import Context, contexts, remember
    from api.main import app

    token = remember(Context(policies, True))
    with TestClient(app, headers={"X-Context": token}) as client:

        def ask(q):
            return client.post("/ask", json={"query": q, "follow_up": True}).json()

        assert "city tier" in ask("G3 meal limit?")["answer"]
        assert "850" in ask("Tier 2")["answer"]
        assert (
            "Travel_Expense_Policy.pdf"
            not in ask("How much is the refund window?")["sources"]
        )
        client.delete("/connect")
        assert token not in contexts


def test_carry_forward_not_entitlement(hr):
    answer = hr.ask("Can an intern carry forward 10 earned leaves?")
    assert "up to 10" in answer["answer"]
    assert "carried forward" in answer["evidence"][0]["chunk_text"]


@pytest.mark.parametrize(
    "amount,above",
    [("1,999", False), ("2000", False), ("2,000.01", True), ("5000", True)],
)
def test_strict_gift_threshold(policies, amount, above):
    answer = policies.ask(f"Must I report a gift of INR {amount}?")
    assert ("5 working days" in answer["answer"]) == above
    assert "2,000" in answer["answer"]


def test_unsupported_expiration(hr):
    assert not hr.ask("Do unused leaves expire?")["sources"]


def test_citation_is_not_a_fabricated_link(policies):
    r = policies.ask("Can you share a link to the refund policy?")
    assert "local file" in r["answer"]
    assert r["sources"] == ["Refund_Policy.pdf"]


def test_malformed_links_and_mismatched_context():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    for link in [
        "https://drive.google.com/unknown",
        "https://docs.google.com/spreadsheets/d/test",
        "not-a-url",
    ]:
        assert (
            client.post("/connect", json={"source": "gdrive", "link": link}).status_code
            == 422
        )
    assert (
        client.post("/sync-drive", headers={"X-Context": "expired"}).status_code == 409
    )


def test_no_miscitation_of_cash(policies):
    r = policies.ask("Are refunds made in cash?")
    assert "original payment method" in r["answer"] and "cash" not in r["answer"]


def test_changed_rates_not_cached(tmp_path):
    from search.travel import HEADER

    table = tmp_path / "rates.txt"
    table.write_text(HEADER + "\nG7, Tier 1 5000 200 300")
    index = Index(Local(tmp_path), Fake(), None)
    index.sync()
    question = "G7 tier 1 hotel limit"
    assert "5,000" in index.ask(question)["answer"]
    table.write_text(HEADER + "\nG7, Tier 1 12400 500 450")
    index.sync()
    assert "12,400" in index.ask(question)["answer"]
    (tmp_path / "other.txt").write_text(HEADER + "\nG7, Tier 1 4000 500 450")
    index.sync()
    assert not index.ask(question)["sources"]
    assert "4,000" in index.ask(question, file_name="other.txt")["answer"]


@pytest.mark.parametrize(
    "q",
    [
        "When do we get paid?",
        "What is the IT helpdesk phone number?",
        "Who is entitled to maternity leave?",
        "What is the office wifi password?",
    ],
)
def test_no_unrelated_answers(policies, q):
    assert policies.ask(q)["sources"] == []


def test_receipt_retention_and_submission_are_different(policies):
    assert not policies.ask("How long should I keep my travel receipts?")["sources"]
    assert (
        "30 days"
        in policies.ask("When do I submit travel claims with receipts?")["answer"]
    )


def test_explicit_receipt_rule_supported(tmp_path):
    (tmp_path / "records.txt").write_text("Keep travel receipts for 5 years.")
    index = Index(Local(tmp_path), Fake(), None)
    index.sync()
    assert "5 years" in index.ask("How long must I keep travel receipts?")["answer"]


def test_delivery_is_not_invoice_date(tmp_path):
    (tmp_path / "Supplier_Email.txt").write_text(
        "Deliveries arrive every Tuesday and Friday."
    )
    (tmp_path / "Vendor.txt").write_text(
        "Invoice due in 45 days. Late delivery penalty 2 percent."
    )
    idx = Index(Local(tmp_path), Fake(), None)
    idx.sync()
    result = idx.ask("When does the supplier deliver, and how late can they be?")
    assert "45" not in result["answer"]
    assert "Tuesday" in result["answer"] and "doesn’t specify" in result["answer"]
    assert result["sources"] == ["Supplier_Email.txt"]


def test_policy_overview(policies):
    r = policies.ask("What is our compliance policy?")
    assert all(
        key in r["answer"]
        for key in ["Gifts", "Data retention", "Reporting", "Training"]
    )
    assert r["sources"] == ["Compliance_Policy.docx"]


def test_money_back(policies):
    from search.conversation import resolve

    q = resolve("What about gift cards?", "What is our refund policy?")
    q = resolve("How long does it take to get the money back?", q)
    assert "7 working days" in policies.ask(q)["answer"]


def test_no_invented_receipt_exception(policies):
    r = policies.ask("How can I submit a travel expense without receipts?")
    assert "30 days with receipts" in r["answer"]
    assert "couldn’t find" in r["answer"]


def test_unstated_penalty_and_eligibility(hr):
    assert not hr.ask(
        "Do I have to pay a penalty for not using my annual learning budget?"
    )["sources"]
    assert not hr.ask("How much is the intern learning budget?")["sources"]


def test_password_minimum(tmp_path):
    (tmp_path / "manual.txt").write_text("Passwords must be at least 17 characters.")
    idx = Index(Local(tmp_path), Fake(), None)
    idx.sync()
    assert "17 characters" in idx.ask("Are 12 character passwords allowed?")["answer"]
