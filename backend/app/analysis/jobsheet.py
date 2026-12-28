"""Summarise one job's internal sheet: who applied (TA) and who was shortlisted (RS).

Cells are recognised by what they contain (mobile, link, P1-P3), because many internal
sheets have no heading row or use different headings.
"""
from __future__ import annotations

import re

from ..normalize import norm_mobile
from .engine import stage_of
from .worklog import WorkLogError


def _find_tab(tabs: list[dict], code: str) -> dict:
    exact = [t for t in tabs if t["name"].strip().upper() == code]
    similar = [t for t in tabs if stage_of(t["name"]) == code]
    if not (exact or similar):
        raise WorkLogError(f"This sheet has no {code} tab.")
    return (exact or similar)[0]


def _people(tab: dict) -> list[dict]:
    """One entry per person. A heading row has none of these values, so it drops out."""
    people: dict = {}
    for row in [tab["columns"], *tab["rows"]]:
        mobile = next((norm_mobile(c) for c in row if re.fullmatch(r"[\d\s+().-]{10,18}", c) and norm_mobile(c)), None)
        link = next((c for c in row if c.lower().startswith(("http://", "https://"))), "")
        priority = next((c.upper() for c in row if re.fullmatch(r"[pP][123]", c)), "")
        key = mobile or link
        if not key:
            continue
        person = people.setdefault(key, {"mobile": mobile or "", "resume": link, "priority": priority})
        person["resume"] = person["resume"] or link
        if priority and (not person["priority"] or priority < person["priority"]):
            person["priority"] = priority
    return list(people.values())


def summarise(tabs: list[dict]) -> dict:
    applied = _people(_find_tab(tabs, "TA"))
    shortlisted = _people(_find_tab(tabs, "RS"))
    shortlisted.sort(key=lambda p: p["priority"] or "P9")
    return {
        "applied": len(applied),
        "shortlisted": len(shortlisted),
        "priority": {label: sum(p["priority"] == label for p in shortlisted) for label in ("P1", "P2", "P3")},
        "no_priority": sum(not p["priority"] for p in shortlisted),
        "candidates": shortlisted,
    }
