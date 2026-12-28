import re
import time
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException

from ..analysis import companysheet, funnel, worklog
from ..auth import viewer
from ..config import settings

router = APIRouter(prefix="/api/v1/funnel", tags=["company funnel"], dependencies=[Depends(viewer)])

CACHE_SECONDS = 600
_cache: dict = {}  # (kind, sheet id) -> (time read, summary). Cuts repeat Google requests.
ROWS_SECONDS = 60
_rows_cache: dict = {}  # work log URL -> (time read, rows)


def _since(rows: list[dict], since: date | None) -> list[dict]:
    return [r for r in rows if not since or _date(r.get("Date & time", "")).date() >= since]


def _rows(refresh: bool = False) -> list[dict]:
    """The Shortlisting tab, one dict per row, with the company name worked out."""
    url = settings.work_log_sheet_url
    hit = _rows_cache.get(url)
    if hit and not refresh and time.monotonic() - hit[0] < ROWS_SECONDS:
        return hit[1]
    tabs = worklog.load(url)
    tab = next((t for t in tabs if t["name"] == "Shortlisting"), None)
    if not tab or "Company Name" not in tab["columns"]:
        raise worklog.WorkLogError("The work log needs a Shortlisting tab with a Company Name column.")
    rows = [dict(zip(tab["columns"], cells)) for cells in tab["rows"]]
    for row in rows:
        row["company"] = row["Company Name"].split(" - ")[0].strip()
    rows = [r for r in rows if r["company"]]
    _rows_cache[url] = (time.monotonic(), rows)
    return rows


def _date(text: str) -> datetime:
    match = re.search(r"([A-Za-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})", text)
    try:
        return datetime.strptime(" ".join(match.groups()), "%b %d %Y") if match else datetime.min
    except ValueError:
        return datetime.min


def _read(kind: str, url: str, refresh: bool) -> dict:
    match = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]+)", url)
    key = (kind, match.group(1))
    hit = _cache.get(key)
    if hit and not refresh and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    tabs = worklog.load(url)
    data = funnel.read_internal(tabs) if kind == "internal" else companysheet.summarise(tabs)
    _cache[key] = (time.monotonic(), data)
    return data


def _job(row: dict) -> str:
    """Each Job ID is one requirement. A row without one stands alone."""
    return row.get("Job ID") or f"{row['Company Name']}, {row.get('Date & time', '')}"


def _sheet_id(url: str) -> str:
    match = re.search(r"docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)", url)
    return match.group(1) if match else ""


def _role(row: dict) -> str:
    """"Acme - Java" -> "java". Without a suffix, the first item under Tech Stack."""
    _, _, suffix = row["Company Name"].partition(" - ")
    return (suffix or row.get("Tech Stack", "").split(",")[0]).strip().lower()


def _listed(sheets: list[dict]) -> set:
    """Everyone in the TA, RS and SP tabs of these internal sheets."""
    return {key for sheet in sheets for batch in sheet["batches"].values() for keys in batch.values() for key in keys}


def _later_people(row: dict, others: list[dict], refresh: bool) -> set | None:
    """For the first job of a role: people listed under later jobs of that role. Otherwise None."""
    same = [r for r in others if _role(r) == _role(row)]
    first = _date(row.get("Date & time", ""))
    if not same or any(_date(r.get("Date & time", "")) <= first for r in same):
        return None
    return _listed([_read("internal", r["Internal Sheets"], refresh)
                    for r in same if _sheet_id(r.get("Internal Sheets", ""))])


def _job_part(sheet: dict, row: dict, others: list[dict], people: set | None,
              later: set | None = None) -> tuple[dict | None, str]:
    """The part of a company sheet shared by several jobs that belongs to this job.

    Tabs are matched by role name ("Angular", "Angular Batch 2"). When jobs share a role,
    the first one keeps everyone except those listed only under a later one; a later one
    keeps those in its own internal sheets. With no matching tab, only its own people count.
    """
    role = _role(row)
    tabs = [t for t in sheet["tabs"]
            if role and re.sub(r"\s*batch.*$", "", t["name"].strip().lower()) == role]
    part = {**sheet, "tabs": tabs} if tabs else sheet
    if tabs and all(_role(other) != role for other in others):
        return part, f"Counted from this company sheet's {', '.join(t['name'].strip() for t in tabs)} tabs."
    if people is None:
        return None, ""
    names = ", ".join(t["name"].strip() for t in tabs)
    if tabs and later is not None:
        keys = {p["mobile"] or p["resume"] for t in tabs for p in t["candidates"]}
        return companysheet.only(part, keys - (later - people)), (
            f"Counted from the {names} tabs of this company sheet. A newer job has the same role, "
            "so people listed only under that job are left out here.")
    matched = "role tabs" if tabs else "tabs"
    return companysheet.only(part, people), (
        f"Several jobs share this company sheet, so only people in this job's internal sheet are counted from its {matched}.")


@router.get("")
def jobs(since: date | None = None):
    """One entry per company and Job ID, newest first."""
    try:
        rows = _since(_rows(), since)
    except worklog.RateLimited as exc:
        raise HTTPException(429, str(exc)) from exc
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
    groups: dict = {}
    for row in rows:
        groups.setdefault((row["company"], _job(row)), []).append(row)
    out = []
    for (name, job), found in groups.items():
        newest = max(found, key=lambda r: _date(r.get("Date & time", "")))
        latest = _date(newest.get("Date & time", ""))
        out.append((latest, {"company": name, "job": job, "title": newest["Company Name"],
                             "latest": "" if latest == datetime.min else latest.strftime("%d %b %Y")}))
    return [entry for _, entry in sorted(out, key=lambda item: item[0], reverse=True)]


@router.get("/company")
def company(name: str, refresh: bool = False, since: date | None = None, job: str | None = None):
    try:
        every = [r for r in _rows(refresh) if r["company"] == name]
    except worklog.RateLimited as exc:
        raise HTTPException(429, str(exc)) from exc
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
    rows = [r for r in _since(every, since) if not job or _job(r) == job]
    if not rows:
        raise HTTPException(404, "That job is not in the work log.")

    data: dict = {"internal": [], "company": []}
    problems, notes, seen = [], [], set()
    for row in rows:
        for kind, column, label in (("internal", "Internal Sheets", "internal sheet"),
                                    ("company", "Company Sheet", "company sheet")):
            url = row.get(column, "")
            sheet = _sheet_id(url)
            if not sheet or (kind, sheet) in seen:
                continue
            seen.add((kind, sheet))
            where = f"{row['Company Name']}, {row.get('Date & time', '')}: {label}"
            try:
                result = _read(kind, url, refresh)
            except worklog.RateLimited as exc:
                # Sheets already read stay cached, so a retry carries on from here.
                raise HTTPException(429, str(exc)) from exc
            except worklog.WorkLogError as exc:
                problems.append(f"{where}. {exc}")
                continue
            title = f"{row['Company Name']}, {row.get('Date & time', '')}"
            data[kind].append({**result, "job": title, "sheet": sheet})
            if result.get("missing"):
                problems.append(f"{where} has no {' or '.join(result['missing'])} tab.")
    for kind, label in (("internal", "internal sheet"), ("company", "company sheet")):
        if not any(k == kind for k, _ in seen):
            problems.append(f"No {label} link in the work log.")

    # A company sheet used by several jobs is split between them.
    if job:
        people = _listed(data["internal"]) if data["internal"] else None
        split = []
        for sheet in data["company"]:
            users = {_job(r): r for r in every if _sheet_id(r.get("Company Sheet", "")) == sheet["sheet"]}
            if len(users) < 2:
                split.append(sheet)
                continue
            others = [r for key, r in users.items() if key != job]
            try:
                later = _later_people(rows[0], others, refresh)
            except worklog.RateLimited as exc:
                raise HTTPException(429, str(exc)) from exc
            except worklog.WorkLogError:
                later = None
            part, note = _job_part(sheet, rows[0], others, people, later)
            if part is None:
                problems.append("The company sheet covers several jobs and this job's internal sheet could not be read.")
            else:
                split.append(part)
                notes.append(note)
        data["company"] = split

    return {
        "company": name,
        "jobs": [{"date": r.get("Date & time", ""), "name": r["Company Name"], "id": r.get("Job ID", ""),
                  "openings": r.get("Openings", ""), "selects": r.get("Selects", "")} for r in rows],
        "problems": problems,
        "notes": notes,
        **funnel.build(data["internal"], data["company"]),
    }
