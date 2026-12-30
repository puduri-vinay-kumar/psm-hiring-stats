import re
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from ..analysis import companysheet, funnel, people, snapshot, worklog
from ..auth import editor, viewer
from ..db import get_db
from ..queries import _csv_safe

router = APIRouter(prefix="/api/v1/funnel", tags=["company funnel"], dependencies=[Depends(viewer)])


INDIA = timezone(timedelta(hours=5, minutes=30))


def _today() -> date:
    """Today in India; a cloud server's own clock runs on UTC."""
    return datetime.now(INDIA).date()


def _month(rows: list[dict]) -> str:
    """The month a job came in: that of its earliest row, as "2026-12" ("" if no date reads)."""
    dates = [d for r in rows if (d := _date(r.get("Date & time", ""))) != datetime.min]
    return min(dates).strftime("%Y-%m") if dates else ""


def _since(rows: list[dict], since: date | None, month: str = "") -> list[dict]:
    """Rows dated on or after since. With a month, only the jobs that came in that month,
    with all their rows, so that each job counts in exactly one month."""
    found = [r for r in rows if not since or _date(r.get("Date & time", "")).date() >= since]
    if not month:
        return found
    groups: dict = {}
    for row in found:
        groups.setdefault((row["company"], _job(row)), []).append(row)
    return [r for r in found if _month(groups[r["company"], _job(r)]) == month]


def _status(text: str) -> str:
    """The "Company Status" cell, worded as in the sheet."""
    value = text.strip().lower()
    if not value:
        return "Not set"
    if "prog" in value:  # the sheet spells it "Progess"
        return "Hiring in Progress"
    return {"hiring done": "Hiring Done", "not hired": "Not Hired",
            "yet to start": "Yet to start"}.get(value, text.strip())


SPELLINGS = {"gena": "GenAI"}
# Related Tech Stack entries shown and filtered as one. Anything not listed stays on its own.
SKILL_GROUPS = {
    "Gen AI": ["genai", "gen ai", "generative ai", "llm", "rag", "langchain", "langgraph", "agentic ai", "ai agents"],
    "AI/ML & Data": ["ai/ml", "machine learning", "pytorch", "tensorflow", "numpy", "pandas"],
    "Frontend": ["html", "css", "javascript", "typescript", "react js", "react", "next.js", "angular"],
    "Node & APIs": ["node js", "node.js", "express.js", "rest apis", "laravel"],
    "Python": ["python", "django"],
    "Java": ["java", "spring boot"],
    ".NET": ["c#", ".net"],
    "Databases": ["sql", "mysql", "mongodb"],
}
GROUP_OF = {item: group for group, items in SKILL_GROUPS.items() for item in items}


def _skills(rows: list[dict]) -> list[str]:
    """The Tech Stack items of a job; notes such as "Kindly check hubspot" are not skills."""
    found: dict = {}
    for row in rows:
        for item in row.get("Tech Stack", "").split(","):
            name = SPELLINGS.get(item.strip().lower(), item.strip())
            if 1 < len(name) <= 25 and not re.search(r"hubspot|drill|based on|kindly", name, re.I):
                found.setdefault(name.lower(), name)
    return list(found.values())


def _groups(rows: list[dict]) -> list[str]:
    """A job's skills as groups, each listed once."""
    return list(dict.fromkeys(GROUP_OF.get(s.lower(), s) for s in _skills(rows)))


def _facts(rows: list[dict]) -> dict:
    """A job's company, status, PC and CRM: from its newest row that fills each one."""
    newest = sorted(rows, key=lambda r: _date(r.get("Date & time", "")), reverse=True)
    last = lambda column: next((r[column].strip() for r in newest if r.get(column, "").strip()), "")
    return {"company": rows[0]["company"], "status": _status(last("Company Status")),
            "pc": last("PC"), "crm": last("CRM"), "skill": _groups(rows)}


def _matching(rows: list[dict], **wanted: str) -> list[dict]:
    """All rows of the jobs whose facts equal every filter that is set."""
    wanted = {key: value for key, value in wanted.items() if value}
    if not wanted:
        return rows
    groups: dict = {}
    for row in rows:
        groups.setdefault((row["company"], _job(row)), []).append(row)
    def fits(facts: dict) -> bool:
        return all(v in facts[k] if k == "skill" else facts[k] == v for k, v in wanted.items())

    keep = {key for key, found in groups.items() if fits(_facts(found))}
    return [r for r in rows if (r["company"], _job(r)) in keep]


def _rows() -> list[dict]:
    """The Shortlisting tab, one dict per row, with the company name worked out."""
    tabs = snapshot.worklog_tabs(get_db())
    tab = next((t for t in tabs if t["name"] == "Shortlisting"), None)
    if not tab or "Company Name" not in tab["columns"]:
        raise worklog.WorkLogError("The work log needs a Shortlisting tab with a Company Name column.")
    rows = [dict(zip(tab["columns"], cells)) for cells in tab["rows"]]
    for row in rows:
        row["company"] = row["Company Name"].split(" - ")[0].strip()
    return [r for r in rows if r["company"]]


def _date(text: str) -> datetime:
    """"Nov 19, 2026", "19 Nov 2026" or "2026-11-19"; datetime.min if none reads.

    "05/11/2026" is not guessed at, since it could be May or November."""
    month_first = re.search(r"([A-Za-z]{3})[a-z]*\.? (\d{1,2}),? (\d{4})", text)
    day_first = re.search(r"(\d{1,2})[ -]([A-Za-z]{3})[a-z]*\.?[ ,-]+(\d{4})", text)
    iso = re.match(r"\s*(\d{4}-\d{2}-\d{2})\b", text)
    try:
        if iso:
            return datetime.strptime(iso.group(1), "%Y-%m-%d")
        if month_first:
            return datetime.strptime(" ".join(month_first.groups()), "%b %d %Y")
        if day_first:
            return datetime.strptime(" ".join(day_first.groups()), "%d %b %Y")
        return datetime.min
    except ValueError:
        return datetime.min


def undated() -> list[str]:
    """Work log rows whose date does not read. Pages that start from a date leave them out."""
    return [f"{r['Company Name']}: " + (f'the date "{text}" could not be read' if text else "no date")
            for r in _rows() if _date(text := r.get("Date & time", "")) == datetime.min]


def _read(kind: str, url: str) -> dict:
    return (snapshot.internal if kind == "internal" else snapshot.company)(get_db(), url)


def _job(row: dict) -> str:
    """Each Job ID is one requirement. A row without one stands alone."""
    return row.get("Job ID") or f"{row['Company Name']}, {row.get('Date & time', '')}"


def _role_name(row: dict) -> str:
    """"Acme - Java" -> "Java". Without a suffix, the first item under Tech Stack."""
    _, _, suffix = row["Company Name"].partition(" - ")
    return (suffix or row.get("Tech Stack", "").split(",")[0]).strip()


def _role(row: dict) -> str:
    return _role_name(row).lower()


def _listed(sheets: list[dict]) -> set:
    """Everyone in the TA, RS and SP tabs of these internal sheets."""
    return {key for sheet in sheets for batch in sheet["batches"].values() for keys in batch.values() for key in keys}


def _later_people(row: dict, others: list[dict]) -> set | None:
    """For the first job of a role: people listed under later jobs of that role. Otherwise None."""
    same = [r for r in others if _role(r) == _role(row)]
    first = _date(row.get("Date & time", ""))
    if not same or any(_date(r.get("Date & time", "")) <= first for r in same):
        return None
    return _listed([_read("internal", r["Internal Sheets"])
                    for r in same if snapshot.sheet_id(r.get("Internal Sheets", ""))])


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


def _mapped_part(sheet: dict, names: list[str], shared: set[str], people: set | None) -> dict:
    """The tabs named for a job, plus the "Selected" tab rows of the people on them.

    A tab also named for another job (shared) keeps only the people in this job's internal sheet.
    """
    wanted = {n.strip().lower() for n in names}
    tabs = [t for t in sheet["tabs"] if t["name"].strip().lower() in wanted]
    tabs = [part for t in tabs for part in (
        companysheet.only({**sheet, "tabs": [t]}, people or set())["tabs"]
        if t["name"].strip().lower() in shared else [t])]
    keys = {p["mobile"] or p["resume"] for t in tabs for p in t["candidates"]}
    listed = [t for t in sheet["tabs"] if t not in tabs and companysheet.lists_selects(t["name"])]
    return {**sheet, "tabs": tabs + companysheet.only({**sheet, "tabs": listed}, keys)["tabs"]}


@router.get("/options")
def options(since: date | None = None):
    """The values each filter can take."""
    try:
        rows = _since(_rows(), since)
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
    groups: dict = {}
    for row in rows:
        groups.setdefault((row["company"], _job(row)), []).append(row)
    facts = [_facts(found) for found in groups.values()]
    values = lambda key: sorted({f[key] for f in facts if f[key]}, key=str.lower)
    skills = sorted({s for f in facts for s in f["skill"]}, key=str.lower)
    return {"companies": values("company"), "statuses": values("status"), "pcs": values("pc"), "crms": values("crm"),
            "skills": skills}


@router.get("")
def jobs(since: date | None = None, month: str = "", company: str = "", status: str = "",
         pc: str = "", crm: str = "", skill: str = ""):
    """One entry per company and Job ID, newest first."""
    try:
        rows = _matching(_since(_rows(), since, month), company=company, status=status, pc=pc, crm=crm, skill=skill)
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
    groups: dict = {}
    for row in rows:
        groups.setdefault((row["company"], _job(row)), []).append(row)
    out = []
    for (name, job), found in groups.items():
        newest = max(found, key=lambda r: _date(r.get("Date & time", "")))
        latest = _date(newest.get("Date & time", ""))
        months = [_month(found)] if _month(found) else []
        out.append((latest, {"company": name, "job": job, "title": newest["Company Name"], "months": months,
                             "role": _role_name(newest), "status": _facts(found)["status"], "skills": _groups(found),
                             "latest": "" if latest == datetime.min else latest.strftime("%d %b %Y")}))
    return [entry for _, entry in sorted(out, key=lambda item: item[0], reverse=True)]


@router.get("/company")
def company(name: str, since: date | None = None, job: str | None = None, month: str = "",
            status: str = "", pc: str = "", crm: str = "", skill: str = ""):
    try:
        every = [r for r in _rows() if r["company"] == name]
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
    rows = _matching([r for r in _since(every, since, month) if not job or _job(r) == job],
                     status=status, pc=pc, crm=crm, skill=skill)
    if not rows:
        raise HTTPException(404, "That job is not in the work log.")
    data, problems, notes = _collect(rows, every, job)
    known = snapshot.products(get_db())  # covers every internal sheet, these rows' included
    return {
        "tabs": funnel.tab_breakdown(_whole_sheets(rows), data["company"], known),
        "mapped": snapshot.tab_map(get_db()).get(job) if job else None,
        "company": name,
        "jobs": [{"date": r.get("Date & time", ""), "name": r["Company Name"], "id": r.get("Job ID", ""),
                  "openings": r.get("Openings", ""), "selects": r.get("Selects", ""),
                  "status": _status(r.get("Company Status", ""))} for r in rows],
        "problems": problems,
        "notes": notes,
        **funnel.build(data["internal"], data["company"], known),
    }


def _whole_sheets(rows: list[dict]) -> list[dict]:
    """Every company sheet behind these rows, with all its tabs. Unreadable ones are skipped."""
    found: dict = {}
    for row in rows:
        url = row.get("Company Sheet", "")
        sheet = snapshot.sheet_id(url)
        if sheet and sheet not in found:
            try:
                found[sheet] = {**_read("company", url), "sheet": sheet}
            except worklog.WorkLogError:
                pass  # reported by _collect
    return list(found.values())


class TabChoice(BaseModel):
    job: str
    tabs: list[str]  # empty: go back to counting by the usual rules


@router.put("/tabs", dependencies=[Depends(editor)])
def choose_tabs(choice: TabChoice):
    """Which company sheet tabs count for one job."""
    try:
        rows = [r for r in _rows() if _job(r) == choice.job]
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not rows:
        raise HTTPException(404, "That job is not in the work log.")
    names = {t["name"] for sheet in _whole_sheets(rows) for t in sheet["tabs"]}
    if not set(choice.tabs) <= names:
        raise HTTPException(400, "That tab is not in this job's company sheet. Sync and try again.")
    if choice.tabs:
        get_db().tab_map.replace_one({"_id": choice.job}, {"_id": choice.job, "tabs": choice.tabs}, upsert=True)
    else:
        get_db().tab_map.delete_one({"_id": choice.job})
    snapshot.forget()
    _people.clear()
    return {"tabs": choice.tabs}


def _collect(rows: list[dict], every: list[dict], job: str | None) -> tuple[dict, list[str], list[str]]:
    """The saved sheets behind these rows. every: all of the company's rows."""

    data: dict = {"internal": [], "company": []}
    problems, notes, seen = [], [], set()
    for row in rows:
        for kind, column, label in (("internal", "Internal Sheets", "internal sheet"),
                                    ("company", "Company Sheet", "company sheet")):
            url = row.get(column, "")
            sheet = snapshot.sheet_id(url)
            if not sheet or (kind, sheet) in seen:
                continue
            seen.add((kind, sheet))
            where = f"{row['Company Name']}, {row.get('Date & time', '')}: {label}"
            try:
                result = _read(kind, url)
            except worklog.WorkLogError as exc:
                problems.append(f"{where}. {exc}")
                continue
            title = f"{row['Company Name']}, {row.get('Date & time', '')}"
            data[kind].append({**result, "job": title, "sheet": sheet})
            if kind == "company":
                unread = [n for n in result.get("skipped", ()) if not re.match(r"form responses", n.strip(), re.I)]
                if unread:
                    notes.append(f"Not read, because they have no Name and Mobile headings: {', '.join(unread)}.")
            if result.get("missing"):
                problems.append(f"{where} has no {' or '.join(result['missing'])} tab.")
    for kind, label in (("internal", "internal sheet"), ("company", "company sheet")):
        if not any(k == kind for k, _ in seen):
            problems.append(f"No {label} link in the work log.")

    # A company sheet used by several jobs is split between them.
    if job:
        people = _listed(data["internal"]) if data["internal"] else None
        split = []
        maps = snapshot.tab_map(get_db())
        mapped = maps.get(job)
        present = {t["name"].strip().lower() for sheet in data["company"] for t in sheet["tabs"]}
        gone = [n for n in mapped or () if n.strip().lower() not in present]
        if gone and data["company"]:
            problems.append(f"The company sheet no longer has the {', '.join(gone)} tab chosen for this job. "
                            + ("Only the other chosen tabs are counted." if len(gone) < len(mapped)
                               else "The usual rules are used until you choose again."))
        for sheet in data["company"]:
            if mapped and len(gone) < len(mapped):
                users = {_job(r) for r in every if snapshot.sheet_id(r.get("Company Sheet", "")) == sheet["sheet"]}
                shared = {n.strip().lower() for other in users - {job} for n in maps.get(other, [])}
                split.append(_mapped_part(sheet, mapped, shared, people))
                note = f"Counted from this company sheet's {', '.join(n for n in mapped if n not in gone)} tabs, as set for this job."
                if note not in notes:
                    notes.append(note)
                continue
            users = {_job(r): r for r in every if snapshot.sheet_id(r.get("Company Sheet", "")) == sheet["sheet"]}
            if len(users) < 2:
                split.append(sheet)
                continue
            others = [r for key, r in users.items() if key != job]
            try:
                later = _later_people(rows[0], others)
            except worklog.WorkLogError:
                later = None
            part, note = _job_part(sheet, rows[0], others, people, later)
            if part is None:
                problems.append("The company sheet covers several jobs and this job's internal sheet could not be read.")
            else:
                split.append(part)
                notes.append(note)
        data["company"] = split
    else:
        data["company"] = [_shown_part(sheet, rows, every) for sheet in data["company"]]

    return data, problems, notes


def _shown_part(sheet: dict, rows: list[dict], every: list[dict]) -> dict:
    """Without one chosen job: the parts of the jobs in these rows, added together.

    The whole sheet is kept when all its jobs are shown and none has tabs set for it.
    """
    shown = {_job(r) for r in rows}
    users = {_job(r) for r in every if snapshot.sheet_id(r.get("Company Sheet", "")) == sheet["sheet"]}
    if users <= shown and not users & snapshot.tab_map(get_db()).keys():
        return sheet
    keys: dict = {}  # tab name -> the people counted from it
    for job in users & shown:
        data, _, _ = _collect([r for r in rows if _job(r) == job], every, job)
        for part in data["company"]:
            if part["sheet"] == sheet["sheet"]:
                for t in part["tabs"]:
                    keys.setdefault(t["name"], set()).update(p["mobile"] or p["resume"] for p in t["candidates"])
    tabs = [part for t in sheet["tabs"] if t["name"] in keys
            for part in companysheet.only({**sheet, "tabs": [t]}, keys[t["name"]])["tabs"]]
    return {**sheet, "tabs": tabs}


_people: dict = {}  # (filters, time of the last sync, tab choices) -> one entry per student


def _students(since: date | None, month: str = "", **wanted: str) -> list[dict]:
    rows = _rows()
    wanted = {k: v for k, v in wanted.items() if v}
    db = get_db()
    key = (id(db.client), db.name, since, month, *sorted(wanted.items()), snapshot.synced_at(db), repr(snapshot.tab_map(db)))
    found_people = _people.get(key)
    if found_people is None:
        groups: dict = {}
        for row in _matching(_since(rows, since, month), **wanted):
            groups.setdefault((row["company"], _job(row)), []).append(row)
        jobs = []
        for (name, job), found in groups.items():
            data, _, _ = _collect(found, [r for r in rows if r["company"] == name], job)
            came = min((d for r in found if (d := _date(r.get("Date & time", ""))) != datetime.min), default=None)
            jobs.append({"job": job, "title": found[-1]["Company Name"], "skills": _groups(found),
                         "date": came.date().isoformat() if came else "", **data})
        found_people = people.build(jobs, snapshot.products(db))
        if since or month or wanted:
            # Someone selected for a job these filters leave out is still placed.
            placed = {p["mobile"] for p in _students(None) if p["placed"]}
            for person in found_people:
                person["placed"] = person["mobile"] in placed
        if len(_people) > 20:
            _people.clear()
        _people[key] = found_people
    return found_people


def _student_list(since, month, q, channel, show, min_applied, failed_in, active_days=0, sort="", unplaced=False,
                  **wanted) -> list[dict]:
    try:
        everyone = _students(since, month, **wanted)
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
    needle = q.strip().lower()
    failed = lambda p: any(j["round"] == failed_in and j["result"] in people.FAILED for j in p["jobs"])
    # "Active": applied to a job that came in during the last so many days.
    cutoff = (_today() - timedelta(days=min(active_days, 36500))).isoformat() if active_days > 0 else ""
    found = [p for p in everyone
             if (not channel or p["type"] == channel) and people.FILTERS.get(show, people.FILTERS[""])(p)
             and not (unplaced and p["placed"])
             and p["applied"] >= min_applied and (not failed_in or failed(p)) and p["last"] >= cutoff
             and (not needle or needle in p["name"].lower() or needle in p["mobile"])]
    return people.SORTS[sort](found) if sort in people.SORTS else found


@router.get("/students")
def students(since: date | None = None, q: str = "", channel: str = "", show: str = "",
             skip: int = 0, limit: int = 50, month: str = "", company: str = "", status: str = "",
             pc: str = "", crm: str = "", skill: str = "", min_applied: int = 1, failed_in: str = "",
             active_days: int = 0, sort: str = "", unplaced: bool = False):
    """Students by how far they got. The job filters decide which jobs are counted."""
    found = _student_list(since, month, q, channel, show, min_applied, failed_in, active_days, sort, unplaced,
                          company=company, status=status, pc=pc, crm=crm, skill=skill)
    skip = max(skip, 0)
    return {"total": len(found), "items": found[skip:skip + max(0, min(limit, 200))]}


@router.get("/students.csv")
def students_csv(since: date | None = None, q: str = "", channel: str = "", show: str = "",
                 month: str = "", company: str = "", status: str = "", pc: str = "", crm: str = "",
                 skill: str = "", min_applied: int = 1, failed_in: str = "", active_days: int = 0, sort: str = "",
                 unplaced: bool = False):
    import csv
    import io

    found = _student_list(since, month, q, channel, show, min_applied, failed_in, active_days, sort, unplaced,
                          company=company, status=status, pc=pc, crm=crm, skill=skill)
    buffer = io.StringIO()
    buffer.write("\ufeff")  # without it Excel garbles names that are not plain English letters
    writer = csv.writer(buffer)
    writer.writerow(["Name", "Mobile", "Product", "Applied", "Shortlisted", "Shared", "Rejected or absent",
                     "Selected", "Rounds cleared", "Newest job applied to", "Jobs"])
    for p in found:
        jobs_text = "; ".join(
            f"{j['title']}: {j['stage']}" + (f", {j['result']}" if j["result"] else "")
            + (f" in {j['round']}" if j["round"] else "") for j in p["jobs"])
        writer.writerow([_csv_safe(v) for v in (p["name"], p["mobile"], p["type"], p["applied"], p["shortlisted"],
                                                p["shared"], p["rejected"], p["selected"], p["cleared"],
                                                p["last"], jobs_text)])
    return Response(buffer.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="students.csv"'})


_company_view = company

ROUND_GROUPS = people.ROUND_GROUPS
RECENT_DAYS = 14  # "new" on the skills table
OUTCOMES = {"Selected": "cleared", "Hired": "cleared", "Rejected": "rejected", "No Show": "no_show"}


def _number(text: str) -> int | None:
    found = re.match(r"\s*(\d+)", text or "")
    return int(found.group(1)) if found else None


@router.get("/insights")
def insights(since: date | None = None, month: str = "", company: str = "", status: str = "",
             pc: str = "", crm: str = "", skill: str = ""):
    """What to act on, worked out from the same numbers the other pages show."""
    wanted = {"company": company, "status": status, "pc": pc, "crm": crm, "skill": skill}
    listed = jobs(since=since, month=month, **wanted)
    rows = _rows()
    products = {t: [0, 0, 0, 0] for t in funnel.TYPES}
    rounds: dict = {}
    skills: dict = {}
    statuses: dict = {}
    team: dict = {"pc": {}, "crm": {}}
    weeks: dict = {}
    recent = _today() - timedelta(days=RECENT_DAYS)
    attention, with_results = [], 0
    for entry in listed:
        mine = [r for r in _since([x for x in rows if x["company"] == entry["company"]], since, month)
                if _job(r) == entry["job"]]
        data = _company_view(name=entry["company"], since=since, job=entry["job"], month=month)
        totals = [s["total"] for s in data["stages"]]
        for number, stage in enumerate(data["stages"]):
            for kind, count in (stage["split"] or {}).items():
                products[kind][number] += count
        openings = max((n for r in mine if (n := _number(r.get("Openings", ""))) is not None), default=None)
        logged = max((n for r in mine if (n := _number(r.get("Selects", ""))) is not None), default=None)
        selects = totals[3] or 0
        tally = statuses.setdefault(entry["status"], {"jobs": 0, "openings": 0, "selects": 0})
        facts = _facts(mine)
        owners = [team[role].setdefault(facts[role] or "Not set", {"jobs": 0, "openings": 0, "selects": 0, "follow_up": 0})
                  for role in ("pc", "crm")]
        came = min((d for r in mine if (d := _date(r.get("Date & time", ""))) != datetime.min), default=None)
        if came:
            monday = came.date() - timedelta(days=came.weekday())
            week = weeks.setdefault(monday.isoformat(), {"jobs": 0, "openings": 0, "applied": 0, "shortlisted": 0})
            week["applied"] += totals[0] or 0
            week["shortlisted"] += totals[1] or 0
            owners.append(week)
        for found in (tally, *owners):
            found["jobs"] += 1
            found["openings"] += openings or 0
            if "selects" in found:
                found["selects"] += selects
        closed = entry["status"] in ("Hiring Done", "Not Hired")
        still_open = 0 if closed else max((openings or 0) - selects, 0)
        exact = _skills(mine)
        for name in _groups(mine):
            found = skills.setdefault(name.lower(), {"name": name, "jobs": 0, "openings": 0, "includes": set(),
                                                     "recent": 0, "open": 0, "ready": dict.fromkeys(funnel.TYPES, 0),
                                                     "products": {t: [0, 0, 0, 0] for t in funnel.TYPES}})
            found["jobs"] += 1
            found["openings"] += openings or 0
            found["includes"].update(s for s in exact if GROUP_OF.get(s.lower(), s) == name)
            found["recent"] += bool(came and came.date() >= recent)
            found["open"] += still_open
            for number, stage in enumerate(data["stages"]):
                for kind, count in (stage["split"] or {}).items():
                    found["products"][kind][number] += count

        updated = False
        for tab in data["rounds"]:
            for item in tab["rounds"]:
                group = next((g for g, pattern in ROUND_GROUPS if re.search(pattern, item["name"], re.I)), None)
                if not group:
                    continue
                updated = True
                found = rounds.setdefault(group, {"cleared": 0, "rejected": 0, "no_show": 0, "waiting": 0})
                for outcome, count in item["counts"].items():
                    found[OUTCOMES.get(outcome, "waiting")] += count
        with_results += updated

        if closed:
            continue
        issues = []
        if totals[2] is None:
            issues.append("No company sheet")
        elif not totals[2]:
            issues.append("Shortlisted, none shared" if totals[1] else "Nothing shared yet")
        else:
            if openings and totals[2] < openings:
                issues.append("Fewer profiles shared than openings")
            if not updated:
                issues.append("No round results filled in")
        if logged is not None and logged != selects:
            issues.append(f"Work log says {logged} selects, company sheet {selects}")
        if issues:
            for found in owners[:2]:
                found["follow_up"] += 1
            attention.append({"job": entry["job"], "title": entry["title"], "status": entry["status"],
                              "days": (_today() - came.date()).days if came else None,
                              "openings": openings, "shortlisted": totals[1], "shared": totals[2],
                              "selects": selects, "issues": issues})

    repeat = dict.fromkeys(funnel.TYPES, 0)
    everyone = _students(since, month, **wanted)
    for person in everyone:
        if people.FILTERS["never_selected"](person):
            repeat[person["type"]] += 1
        if not person["placed"]:  # ready for a skill: shortlisted for it before, not placed yet
            for name in {g for j in person["jobs"] if j["stage"] != people.STAGES[0] for g in j["skills"]}:
                if name.lower() in skills:
                    skills[name.lower()]["ready"][person["type"]] += 1
    best = people.SORTS["prospects"]([p for p in everyone if people.FILTERS["prospects"](p)])[:10]
    rows_of = lambda found: [{"name": name, **found[name]} for name in sorted(found, key=str.lower)]
    return {
        "jobs": len(listed), "with_results": with_results,
        "products": [{"name": kind, "stages": counts} for kind, counts in products.items()],
        "statuses": [{"name": name, **found} for name, found in sorted(statuses.items())],
        "attention": sorted(attention, key=lambda a: -(a["days"] or 0)),
        "rounds": [{"name": name, **rounds[name]} for name in ("Screening", "Assignment / assessment", "Technical", "HR")
                   if name in rounds],
        "skills": [{**s, "includes": sorted(s["includes"], key=str.lower)}
                   for s in sorted(skills.values(), key=lambda s: (-s["jobs"], -s["openings"], s["name"].lower()))],
        "repeat_shortlisted": repeat,
        "recent_days": RECENT_DAYS,
        "team": {"pc": rows_of(team["pc"]), "crm": rows_of(team["crm"])},
        "weeks": [{"week": week, **weeks[week]} for week in sorted(weeks)],
        "prospects": [{"mobile": p["mobile"], "name": p["name"], "type": p["type"], "applied": p["applied"],
                       "shortlisted": p["shortlisted"], "cleared": p["cleared"], "last": p["last"],
                       "skills": sorted({g for j in p["jobs"] if j["stage"] != people.STAGES[0] for g in j["skills"]})}
                      for p in best],
    }


@router.get("/match")
def match(job: str, since: date | None = None, product: str = "", limit: int = 50):
    """Students to consider for a job: shortlisted for jobs needing the same skills, never
    selected, and not already applied to this one. Skills come from the jobs, not from resumes."""
    try:
        rows = _rows()
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
    mine = [r for r in rows if _job(r) == job]
    if not mine:
        raise HTTPException(404, "That job is not in the work log.")
    groups: dict = {}
    for row in rows:
        groups.setdefault(_job(row), []).append(row)
    skills_of = {key: _skills(found) for key, found in groups.items()}
    needed = {s.lower(): s for s in skills_of[job]}
    found = []
    for person in _students(since):
        if person["placed"] or any(j["job"] == job for j in person["jobs"]):
            continue
        if product and person["type"] != product:
            continue
        shortlisted = [j for j in person["jobs"] if j["stage"] != people.STAGES[0]]
        have = {s.lower() for j in shortlisted for s in skills_of.get(j["job"], ())}
        matched = [name for key, name in needed.items() if key in have]
        if matched:
            found.append({"mobile": person["mobile"], "name": person["name"], "type": person["type"],
                          "matched": matched, "shortlisted": len(shortlisted),
                          "jobs": [j["title"] for j in shortlisted]})
    found.sort(key=lambda p: (-len(p["matched"]), -p["shortlisted"], p["name"].lower()))
    return {"skills": list(needed.values()), "total": len(found), "items": found[:max(0, min(limit, 500))]}
