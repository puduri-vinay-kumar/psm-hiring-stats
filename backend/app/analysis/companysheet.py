"""Summarise a company sheet: the profiles shared with a company and how each round went.

A candidate tab has name and mobile headings. Form response tabs are skipped. Only name,
mobile, resume and round columns are returned (not email, marks or address).
"""
from __future__ import annotations

import re

from ..normalize import norm_mobile
from .worklog import WorkLogError

ROUND = re.compile(r"round|status|screening|assessment|assignment|joining date|\b(tr|mr|hr)\b", re.I)
NOT_ROUND = re.compile(r"link|timing|@", re.I)
STATUSES = ["Selected", "Hired", "Rejected", "Hold", "No Show", "Scheduled", "Assessment sent"]


def _column(headings: list[str], pattern: str) -> int | None:
    return next((i for i, h in enumerate(headings) if re.search(pattern, h, re.I)), None)


def lists_selects(name: str) -> bool:
    """A "Selected Candidates" tab, but not "Not Selected"."""
    return bool(re.search(r"selected", name, re.I)) and not re.search(r"\b(not|non|un)[ _-]*selected", name, re.I)


def _status(value: str) -> str:
    return next((s for s in STATUSES if s.lower() == value.strip().lower()), "Other")


def _candidate_tab(tab: dict) -> dict | None:
    headings = tab["columns"]
    name = _column(headings, r"^(full[ _]*)?name$")
    mobile = _column(headings, r"mobile")
    if name is None or mobile is None or _column(headings, r"^timestamp$") is not None:
        return None
    resume = _column(headings, r"^resume( link)?$")
    rounds = [i for i, h in enumerate(headings) if ROUND.search(h) and not NOT_ROUND.search(h)]
    people = [
        {
            "name": row[name],
            # A typo such as a 9-digit number is kept; "#ERROR!" is not a number, and two of
            # them must not look like one person.
            "mobile": norm_mobile(row[mobile]) or (row[mobile] if re.search(r"\d", row[mobile]) else ""),
            "resume": row[resume] if resume is not None else "",
            "rounds": [row[i] for i in rounds],
        }
        for row in tab["rows"]
        if row[name] or row[mobile]
    ]
    return {"name": tab["name"], "rounds": [headings[i] for i in rounds],
            "counts": _counts(len(rounds), people), "candidates": people}


def _counts(rounds: int, people: list[dict]) -> list[dict]:
    counts = []
    for n in range(rounds):
        found = [_status(p["rounds"][n]) for p in people if p["rounds"][n]]
        counts.append({s: found.count(s) for s in [*STATUSES, "Other"] if s in found})
    return counts


def only(summary: dict, keys: set[str]) -> dict:
    """The same summary limited to candidates whose mobile or resume link is in keys."""
    tabs = []
    for tab in summary["tabs"]:
        people = [p for p in tab["candidates"] if p["mobile"] in keys or p["resume"] in keys - {""}]
        if people:
            tabs.append({**tab, "candidates": people, "counts": _counts(len(tab["rounds"]), people)})
    return {**summary, "tabs": tabs}


def _hired(tab: dict) -> set[str]:
    """Mobiles (or links, or names) marked Hired, finally Selected, or listed on a "Selected Candidates" tab."""
    listed = lists_selects(tab["name"])
    final = [n for n, h in enumerate(tab["rounds"]) if re.search(r"final", h, re.I)]
    return {
        p["mobile"] or p["resume"] or p["name"]
        for p in tab["candidates"]
        if listed or any(_status(v) == "Hired" for v in p["rounds"])
        or any(_status(p["rounds"][n]) == "Selected" for n in final)
    }


def summarise(tabs: list[dict]) -> dict:
    found = [t for t in map(_candidate_tab, tabs) if t]
    if not found:
        raise WorkLogError("No tab in this sheet has name and mobile columns.")
    return {
        "profiles": len({p["mobile"] or p["resume"] or p["name"] for t in found for p in t["candidates"]}),
        "hired": len(set().union(*map(_hired, found))),
        "tabs": found,
        "skipped": [t["name"] for t in tabs if t["name"] not in {f["name"] for f in found}],
    }
