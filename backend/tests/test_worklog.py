import io
import time
from datetime import datetime

from openpyxl import Workbook

from app.analysis import companysheet, jobsheet, worklog
from app.config import settings
from test_api import H, client  # noqa: F401  (client is a fixture)


def test_every_tab_is_read_and_blanks_are_trimmed():
    book = Workbook()
    first = book.active
    first.title = "Daily"
    first.append(["Date", "Company", "Openings", None])
    first.append([None, None, None, None])
    first.append([datetime(2026, 10, 16), "Acme", 4.0, None])
    book.create_sheet("Empty")
    data = io.BytesIO()
    book.save(data)

    assert worklog.parse_xlsx(data.getvalue()) == [
        {"name": "Daily", "columns": ["Date", "Company", "Openings"], "rows": [["16 Oct 2026", "Acme", "4"]]},
        {"name": "Empty", "columns": [], "rows": []},
    ]


def test_work_log_needs_login(client):
    assert client.get("/api/v1/worklog").status_code == 401


def test_work_log_asks_for_a_first_sync(client):
    r = client.get("/api/v1/worklog", headers=H)
    assert r.status_code == 400 and "Sync with sheets" in r.json()["detail"]


def test_sync_reports_a_missing_link(client, monkeypatch):
    monkeypatch.setattr(settings, "work_log_sheet_url", "")
    client.post("/api/v1/sync", headers=H)
    for _ in range(100):
        status = client.get("/api/v1/sync", headers=H).json()
        if not status["running"]:
            break
        time.sleep(0.05)
    assert "WORK_LOG_SHEET_URL" in status["error"]


def test_internal_sheet_without_headings_is_summarised():
    tabs = [
        worklog.table("TA", [["https://x/1", "9876543210"], ["https://x/2", "9876543211"],
                             ["https://x/1", "9876543210"], ["https://x/3", ""]]),
        worklog.table("RS", [["Mobile Number", "Resume", "Priority"], ["+91 98765 43211", "https://x/2", "p2"],
                             ["9876543210", "https://x/1", "P1"]]),
    ]
    out = jobsheet.summarise(tabs)
    assert out["applied"] == 3 and out["shortlisted"] == 2
    assert out["priority"] == {"P1": 1, "P2": 1, "P3": 0} and out["no_priority"] == 0
    assert [p["priority"] for p in out["candidates"]] == ["P1", "P2"]


def test_upload_rejects_a_non_excel_file(client):
    r = client.post("/api/v1/worklog/internal", headers=H, files={"file": ("a.xlsx", b"not excel")})
    assert r.status_code == 400 and "xlsx" in r.json()["detail"]


def test_service_account_reads_all_tabs_in_one_request(monkeypatch):
    class Tab:
        def __init__(self, title):
            self.title = title

    class Book:
        calls = []

        def worksheets(self):
            return [Tab("TA"), Tab("Bob's list")]

        def values_batch_get(self, ranges):
            self.calls.append(ranges)
            return {"valueRanges": [{"values": [["a", "b"], ["1"]]}, {}]}

    class Client:
        def open_by_key(self, key):
            return Book()

    monkeypatch.setattr(worklog, "service_account_email", lambda: "bot@example.com")
    monkeypatch.setattr(worklog, "sheets_client", lambda: Client())
    tabs = worklog.load("https://docs.google.com/spreadsheets/d/abc/edit")
    assert Book.calls == [["'TA'", "'Bob''s list'"]]
    assert tabs[0]["rows"] == [["1", ""]]
    assert tabs[1] == {"name": "Bob's list", "columns": [], "rows": []}


def test_company_sheet_counts_rounds_and_hides_other_columns():
    tabs = [
        worklog.table("JD-1", [["Full Name", "Mobile Number", "Email Id", "Resume", "TR Round 1", "Final Status"],
                               ["Asha", "9876543210", "a@x.com", "https://r/1", "selected", "Hired"],
                               ["Ravi", "9876543211", "r@x.com", "https://r/2", "Rejected", ""]]),
        worklog.table("Form Responses 1", [["Timestamp", "Full Name", "Mobile"], ["t", "Asha", "9876543210"]]),
    ]
    out = companysheet.summarise(tabs)
    assert (out["profiles"], out["hired"], out["skipped"]) == (2, 1, ["Form Responses 1"])
    assert out["tabs"][0]["rounds"] == ["TR Round 1", "Final Status"]
    assert out["tabs"][0]["counts"] == [{"Selected": 1, "Rejected": 1}, {"Hired": 1}]
    assert "a@x.com" not in str(out)


def test_repeated_wrong_passwords_are_paused(client):
    from app.routers import auth
    try:
        codes = [client.post("/api/v1/auth/login", json={"email": "x@y.zz", "password": "no"}).status_code for _ in range(11)]
        assert codes == [401] * 10 + [429]
        assert client.post("/api/v1/auth/login", json={"email": "other@y.zz", "password": "no"}).status_code == 401
    finally:
        auth._failed.clear()
