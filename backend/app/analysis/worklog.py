"""Read every tab of one Google Sheet for the Work log page (read only).

With a service account key, the sheet only needs to be shared with that account.
Without a key, this works only while the sheet is viewable by anyone with the link.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime

import requests
from google.auth.exceptions import TransportError

from .sheets import service_account_email, sheets_client

MAX_BYTES = 10 * 1024 * 1024


class WorkLogError(ValueError):
    """A problem with the sheet that the user can fix."""


class RateLimited(WorkLogError):
    """Google's read limit was reached or it had a passing fault; the same request works a little later."""


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y %H:%M" if (value.hour or value.minute) else "%d %b %Y")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def table(name: str, values) -> dict:
    """First filled row is the header. Blank rows and unused trailing columns are dropped."""
    rows = [[_text(v) for v in row] for row in values]
    rows = [row for row in rows if any(row)]
    width = max((i + 1 for row in rows for i, cell in enumerate(row) if cell), default=0)
    rows = [(row + [""] * width)[:width] for row in rows]
    return {"name": name, "columns": rows[0] if rows else [], "rows": rows[1:]}


def parse_xlsx(data: bytes) -> list[dict]:
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        return [table(ws.title, ws.iter_rows(values_only=True)) for ws in book.worksheets]
    finally:
        book.close()


def _download_public(sheet_id: str) -> bytes:
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx"
    try:
        response = requests.get(url, timeout=30)
    except requests.RequestException as exc:
        raise WorkLogError("Could not reach Google Sheets. Try again.") from exc
    # A private sheet answers with a sign-in page, not an .xlsx (zip) file.
    if not response.ok or not response.content.startswith(b"PK"):
        raise WorkLogError("Could not open the sheet. Add a Google service account key and share the sheet with it.")
    if len(response.content) > MAX_BYTES:
        raise WorkLogError("The sheet is larger than 10 MB.")
    return response.content


def load(url: str) -> list[dict]:
    match = re.search(r"docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)", url)
    if not match:
        raise WorkLogError("WORK_LOG_SHEET_URL is not set to a Google Sheet link.")
    email = service_account_email()
    if not email:
        return parse_xlsx(_download_public(match.group(1)))
    try:
        book = sheets_client().open_by_key(match.group(1))
        names = [ws.title for ws in book.worksheets()]
        # One request for all tabs: a request per tab soon hits Google's per-minute read limit.
        ranges = ["'" + name.replace("'", "''") + "'" for name in names]
        found = book.values_batch_get(ranges)["valueRanges"]
        return [table(name, item.get("values", [])) for name, item in zip(names, found)]
    except Exception as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if code == 429:
            raise RateLimited("Google is limiting requests. Wait a minute and try again.") from exc
        if code and code >= 500:
            raise RateLimited("Google Sheets had a problem. Try again in a few minutes.") from exc
        if isinstance(exc, (requests.RequestException, TransportError)):
            raise WorkLogError("Could not reach Google Sheets. Check the internet connection and sync again.") from exc
        raise WorkLogError(f"Could not open the sheet. Check that it is shared with {email}.") from exc
