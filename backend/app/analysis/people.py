"""One row per student across jobs: what they applied to and how far they got."""
from __future__ import annotations

import re

from . import companysheet, funnel

STAGES = ["Applied", "Resume shortlisted", "Shared with company", "Selected"]
ROUND_GROUPS = [("Assignment / assessment", r"assign|assess"), ("Screening", r"screen|screenig|resume"),
                ("HR", r"\bhr\b"), ("Technical", r"\btr\b|technical|\bmr\b")]
FAILED = ("Rejected", "No Show")
_RANK = {"No result yet": 0, "In process": 1, "No Show": 2, "Rejected": 3}


def _round_result(tab: dict, person: dict) -> tuple[str, str, int]:
    """How a shared profile is doing: (result, the round it failed in if it did, rounds cleared)."""
    filled = [(tab["rounds"][i], companysheet._status(value)) for i, value in enumerate(person["rounds"])
              if value.strip() and not re.search("date", tab["rounds"][i], re.I)]
    if not filled:
        return "No result yet", "", 0
    cleared = sum(status in ("Selected", "Hired") for _, status in filled)
    bad = next(((name, status) for name, status in filled if status in FAILED), None)
    if not bad:
        return "In process", "", cleared
    group = next((g for g, pattern in ROUND_GROUPS if re.search(pattern, bad[0], re.I)), bad[0].strip())
    return bad[1], group, cleared


def _job_stages(internal: list[dict], company: list[dict]) -> tuple[dict, dict, dict]:
    """For one job: mobile -> furthest stage (an index into STAGES), names, and round results."""
    stages: dict = {}
    names: dict = {}
    results: dict = {}

    def reach(keys, stage: int) -> None:
        for key in keys:
            if key.isdigit():  # people are matched by mobile; a bare resume link is skipped
                stages[key] = max(stage, stages.get(key, 0))

    for sheet in internal:
        reach(sheet["applied"], 0)
        reach(sheet["shortlisted"], 1)
        for batch in sheet["batches"].values():
            reach(batch.get("SP", ()), 2)
        names.update(sheet.get("names", {}))
    for sheet in company:
        for tab in sheet["tabs"]:
            reach([p["mobile"] for p in tab["candidates"]], 2)
            names.update({p["mobile"]: p["name"] for p in tab["candidates"] if p["name"]})
            if companysheet.lists_selects(tab["name"]):
                continue
            for person in tab["candidates"]:
                found = _round_result(tab, person)
                if _RANK[found[0]] >= _RANK[results.get(person["mobile"], ("No result yet", "", 0))[0]]:
                    results[person["mobile"]] = found
        for tab in sheet["tabs"]:
            reach(companysheet._hired(tab), 3)
    return stages, names, results


def build(jobs: list[dict], known: dict | None = None) -> list[dict]:
    """jobs: {"job", "title", "internal": [...], "company": [...]}, one per Job ID."""
    people: dict = {}
    names: dict = {}
    types: dict = {mobile: set(products) for mobile, products in (known or {}).items()}
    for job in jobs:
        for sheet in job["internal"]:
            for mobile, products in sheet["products"].items():
                types.setdefault(mobile, set()).update(products)
        stages, found, results = _job_stages(job["internal"], job["company"])
        names.update(found)
        for mobile, stage in stages.items():
            result, failed_round, cleared = results.get(mobile, ("No result yet", "", 0))
            if stage != 2:
                result, failed_round = "", ""
            people.setdefault(mobile, []).append({
                "job": job["job"], "title": job["title"], "stage": STAGES[stage], "date": job.get("date", ""),
                "result": result, "round": failed_round, "cleared": cleared, "skills": job.get("skills", [])})

    out = []
    for mobile, found in people.items():
        kind = funnel.student_type(types.get(mobile, set()))
        if not kind:  # Intensive Offline is left out everywhere
            continue
        found.sort(key=lambda j: (STAGES.index(j["stage"]), j["date"]), reverse=True)  # furthest first, then newest
        reached = [STAGES.index(j["stage"]) for j in found]
        out.append({
            "mobile": mobile, "name": names.get(mobile, ""), "type": kind, "jobs": found,
            "applied": len(found), "shortlisted": sum(s >= 1 for s in reached),
            "shared": sum(s >= 2 for s in reached), "selected": sum(s == 3 for s in reached),
            "rejected": sum(j["result"] in FAILED for j in found),
            "cleared": sum(j["cleared"] for j in found),  # interview rounds passed, across jobs
            "placed": any(s == 3 for s in reached),  # the caller widens this to every job
            "last": max(j["date"] for j in found),  # date of the newest job they applied to
        })
    return sorted(out, key=lambda p: (-p["selected"], -p["shortlisted"], -p["applied"], p["name"].lower()))


def _any(result: str):
    return lambda p: any(j["result"] == result for j in p["jobs"])


FILTERS = {
    "": lambda p: True,
    "never_shortlisted": lambda p: p["shortlisted"] == 0,
    "shortlisted": lambda p: p["shortlisted"] > 0,
    "not_shared": lambda p: p["shortlisted"] > 0 and not p["shared"],
    "shared": lambda p: p["shared"] > 0,
    "waiting": _any("No result yet"),
    "in_process": _any("In process"),
    "rejected": _any("Rejected"),
    "no_show": _any("No Show"),
    "selected": lambda p: p["selected"] > 0,
    "never_selected": lambda p: p["shortlisted"] >= 2 and not p["placed"],
    "prospects": lambda p: p["shortlisted"] > 0 and not p["placed"],
}

# Orderings for a list; anything else keeps the default order.
SORTS = {
    "recent": lambda found: sorted(found, key=lambda p: p["last"], reverse=True),
    "applied": lambda found: sorted(found, key=lambda p: -p["applied"]),
    "prospects": lambda found: sorted(found, key=lambda p: (-p["cleared"], -p["shortlisted"],
                                                            -p["shortlisted"] / p["applied"])),
}
