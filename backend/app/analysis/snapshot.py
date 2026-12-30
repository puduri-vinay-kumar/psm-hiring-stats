"""A saved copy of the work log and every sheet it links to.

Pages read only from the database. Google Sheets is read when someone syncs.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timezone

from ..config import settings
from . import companysheet, funnel, jobsheet, worklog

log = logging.getLogger("analytics-api")

COLUMNS = {"internal": "Internal Sheets", "company": "Company Sheet"}
NOT_SYNCED = 'This has not been saved yet. Click "Sync with sheets".'
RETRY_SECONDS, RETRIES = 20, 15  # waiting out Google's per-minute read limit

_lock = threading.Lock()
_progress = {"running": False, "done": 0, "total": 0, "error": ""}


def sheet_id(url: str) -> str:
    match = re.search(r"docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)", url)
    return match.group(1) if match else ""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- reading the saved copy ----------

_memory: dict = {}  # (client, database, what) -> (time of the sync it was read after, value)


_recent: dict = {}  # (client, database, what) -> (when read, value)
FRESH_SECONDS = 5  # one page load asks many times; a cloud database is a round trip each


def _lately(db, what: str, load):
    key = (id(db.client), db.name, what)
    hit = _recent.get(key)
    if hit and time.monotonic() - hit[0] < FRESH_SECONDS:
        return hit[1]
    value = load()
    _recent[key] = (time.monotonic(), value)
    return value


def forget() -> None:
    """Call after changing the sync time or the tab choices."""
    _recent.clear()


def tab_map(db) -> dict:
    """Job -> the company sheet tabs chosen for it."""
    return _lately(db, "tab_map", lambda: {d["_id"]: d["tabs"] for d in db.tab_map.find()})


def synced_at(db) -> str | None:
    return _lately(db, "stamp", lambda: (db.sync_state.find_one({"_id": "sync"}) or {}).get("synced_at"))


def _cached(db, what: str, load):
    """Keep what was read until the next sync. Callers must not change what they get."""
    stamp = synced_at(db)
    if stamp is None:
        return load()
    hit = _memory.get((id(db.client), db.name, what))
    if hit and hit[0] == stamp:
        return hit[1]
    value = load()
    _memory[id(db.client), db.name, what] = (stamp, value)
    return value


def _docs(db) -> dict:
    """Every saved sheet, fetched in one go: one at a time is slow from a cloud database."""
    return _cached(db, "docs", lambda: {d["_id"]: d for d in db.sheet_snapshot.find()})


def worklog_tabs(db) -> list[dict]:
    doc = _docs(db).get("worklog")
    if not doc:
        raise worklog.WorkLogError(NOT_SYNCED)
    return doc["tabs"]


def _saved(db, kind: str, url: str) -> dict:
    doc = _docs(db).get(f"{kind}:{sheet_id(url)}")
    if not doc:
        raise worklog.WorkLogError(NOT_SYNCED)
    if "data" not in doc:
        raise worklog.WorkLogError(doc["error"])
    return doc["data"]


def company(db, url: str) -> dict:
    return _saved(db, "company", url)


def internal(db, url: str) -> dict:
    """funnel.read_internal() of one internal sheet (the database stores sets as lists)."""
    return _cached(db, f"internal:{sheet_id(url)}", lambda: _internal(db, url))


def _internal(db, url: str) -> dict:
    data = _saved(db, "internal", url)["funnel"]
    return {
        "applied": set(data["applied"]),
        "shortlisted": set(data["shortlisted"]),
        "batches": {int(n): {code: set(keys) for code, keys in b.items()} for n, b in data["batches"].items()},
        "products": {mobile: set(names) for mobile, names in data["products"].items()},
        "missing": data["missing"],
        "names": data.get("names", {}),
    }


def products(db) -> dict:
    """mobile -> products, from every saved internal sheet: a student is often labelled
    in one job's sheet and not in another's."""
    def load():
        found: dict = {}
        for key, doc in _docs(db).items():
            if not key.startswith("internal:"):
                continue
            for mobile, names in doc.get("data", {}).get("funnel", {}).get("products", {}).items():
                found.setdefault(mobile, set()).update(names)
        return found

    return _cached(db, "products", load)


def internal_summary(db, url: str) -> dict:
    data = _saved(db, "internal", url)
    if data["summary"] is None:
        raise worklog.WorkLogError(data["summary_error"])
    return data["summary"]


# ---------- syncing ----------

def _digest(kind: str, tabs: list[dict]) -> dict:
    if kind == "company":
        return companysheet.summarise(tabs)
    data = funnel.read_internal(tabs)
    try:
        summary, summary_error = jobsheet.summarise(tabs), ""
    except worklog.WorkLogError as exc:
        summary, summary_error = None, str(exc)
    return {
        "funnel": {
            "applied": sorted(data["applied"]),
            "shortlisted": sorted(data["shortlisted"]),
            "batches": {str(n): {code: sorted(keys) for code, keys in b.items()} for n, b in data["batches"].items()},
            "products": {mobile: sorted(names) for mobile, names in data["products"].items()},
            "missing": data["missing"],
            "names": data["names"],
        },
        "summary": summary,
        "summary_error": summary_error,
    }


def _load(url: str) -> list[dict]:
    for _ in range(RETRIES):
        try:
            return worklog.load(url)
        except worklog.RateLimited:
            time.sleep(RETRY_SECONDS)
    return worklog.load(url)


def sync(db) -> None:
    """Read everything again. A sheet that fails keeps its last saved copy."""
    tabs = _load(settings.work_log_sheet_url)
    # Checked before anything is saved: without these the sync would find no links and delete every saved sheet.
    shortlisting = next((t for t in tabs if t["name"] == "Shortlisting"), None)
    if not shortlisting:
        raise worklog.WorkLogError('The work log has no "Shortlisting" tab. Nothing was changed. '
                                   "Check the tab name and sync again.")
    absent = [c for c in ("Company Name", "Date & time", "Job ID", *COLUMNS.values()) if c not in shortlisting["columns"]]
    if absent:
        raise worklog.WorkLogError(f"The Shortlisting tab has no {' or '.join(absent)} column. Nothing was changed. "
                                   "Check the headings and sync again.")
    links: dict = {}
    for cells in shortlisting["rows"]:
        row = dict(zip(shortlisting["columns"], cells))
        for kind, column in COLUMNS.items():
            if sheet_id(row.get(column, "")):
                label = f"{row.get('Company Name', '')}, {row.get('Date & time', '')}: {kind} sheet"
                links.setdefault(f"{kind}:{sheet_id(row[column])}", (kind, row[column], label))

    db.sheet_snapshot.replace_one({"_id": "worklog"}, {"_id": "worklog", "tabs": tabs}, upsert=True)
    _progress.update(done=0, total=len(links))
    failed = []
    for key, (kind, url, label) in links.items():
        try:
            doc = {"_id": key, "data": _digest(kind, _load(url)), "error": "", "synced_at": _now()}
            db.sheet_snapshot.replace_one({"_id": key}, doc, upsert=True)
        except Exception as exc:  # one bad sheet must not stop the rest
            if not isinstance(exc, worklog.WorkLogError):
                log.exception("sync failed for %s", key)
            message = str(exc) if isinstance(exc, worklog.WorkLogError) else "The sheet could not be processed."
            failed.append(f"{label}. {message}")
            db.sheet_snapshot.update_one({"_id": key}, {"$set": {"error": message}}, upsert=True)
        _progress["done"] += 1
    db.sheet_snapshot.delete_many({"_id": {"$nin": ["worklog", *links]}})
    db.sync_state.replace_one({"_id": "sync"}, {"_id": "sync", "synced_at": _now(), "failed": failed}, upsert=True)
    _memory.clear()  # also drops sheets no longer linked
    forget()


def _run(db) -> None:
    try:
        sync(db)
    except worklog.WorkLogError as exc:
        _progress["error"] = str(exc)
    except Exception:
        log.exception("sync failed")
        _progress["error"] = "Sync failed. Try again."
    finally:
        _progress["running"] = False


def start(db) -> None:
    """Sync in the background; a second request while one is running does nothing."""
    with _lock:
        if _progress["running"]:
            return
        _progress.update(running=True, done=0, total=0, error="")
    threading.Thread(target=_run, args=(db,), daemon=True).start()


def status(db) -> dict:
    last = db.sync_state.find_one({"_id": "sync"}) or {}
    return {**_progress, "synced_at": last.get("synced_at"), "failed": last.get("failed", [])}
