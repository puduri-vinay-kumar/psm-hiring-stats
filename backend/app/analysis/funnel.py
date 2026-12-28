"""One company's funnel, from applications to final selects, split by student type.

Applied and resume shortlisted come from the TA and RS tabs of its internal sheets; profiles
shared and final selects from its company sheet. The student type comes from the "product"
column in the internal sheets, matched by mobile number.
"""
from __future__ import annotations

import re

from ..normalize import norm_mobile
from . import companysheet, jobsheet

TYPES = ["Academy", "Intensive", "External", "Not recorded"]
# "TA", "TA2", "TA_B2", "TA-3": the number is the batch; a tab without one is batch 1.
STAGE_TAB = re.compile(r"(TA|RS|SP)(?:[-_ ]?B?(\d))?", re.I)


def student_type(products: set[str]) -> str | None:
    """None means Intensive Offline only, which is left out of every count."""
    names = {p.upper() for p in products}
    offline = {p for p in names if "INTENSIVE" in p and "OFFLINE" in p}
    for label in ("Academy", "Intensive", "External"):
        if any(label.upper() in p for p in names - offline):
            return label
    return None if offline else "Not recorded"


def read_internal(tabs: list[dict]) -> dict:
    """The mobiles (or links) per batch in the TA, RS and SP tabs, and each mobile's products."""
    batches: dict = {}
    for tab in tabs:
        match = STAGE_TAB.fullmatch(tab["name"].strip())
        if match:
            keys = {p["mobile"] or p["resume"] for p in jobsheet._people(tab)}
            batch = batches.setdefault(int(match.group(2) or 1), {})
            batch.setdefault(match.group(1).upper(), set()).update(keys)

    def every(code: str) -> set:
        return set().union(*(b.get(code, set()) for b in batches.values()))

    out: dict = {
        "applied": every("TA"), "shortlisted": every("RS"), "batches": batches, "products": {},
        "missing": [code for code in ("TA", "RS") if not any(code in b for b in batches.values())],
    }
    for tab in tabs:
        headings = [h.lower() for h in tab["columns"]]
        mobiles = [i for i, h in enumerate(headings) if re.search(r"mobile|phone", h)]
        if "product" not in headings or not mobiles:
            continue
        product = headings.index("product")
        for row in tab["rows"]:
            for i in mobiles:
                mobile = norm_mobile(row[i])
                if mobile and row[product]:
                    out["products"].setdefault(mobile, set()).add(row[product])
    return out


def _stage(label: str, keys: set | None, types: dict) -> dict:
    if keys is None:
        return {"label": label, "total": None, "split": None}
    split = dict.fromkeys(TYPES, 0)
    for key in keys:
        kind = student_type(types.get(key, set()))
        if kind:
            split[kind] += 1
    return {"label": label, "total": sum(split.values()), "split": split}


def build(internal: list[dict], company: list[dict]) -> dict:
    """internal: read_internal() results. company: companysheet.summarise() results."""
    types: dict = {}
    for sheet in internal:
        for mobile, products in sheet["products"].items():
            types.setdefault(mobile, set()).update(products)

    applied = set().union(*(s["applied"] for s in internal)) if internal else None
    shortlisted = set().union(*(s["shortlisted"] for s in internal)) if internal else None
    shared, selects, names = None, None, {}
    if company:
        shared, selects = set(), set()
        for sheet in company:
            for tab in sheet["tabs"]:
                for person in tab["candidates"]:
                    key = person["mobile"] or person["resume"] or person["name"]
                    names.setdefault(key, person["name"])
                    if not re.search("selected", tab["name"], re.I):
                        shared.add(key)
                selects |= companysheet._hired(tab)

    final = []
    for key in selects or ():
        kind = student_type(types.get(key, set()))
        if kind:
            final.append({"name": names.get(key, ""), "mobile": key, "type": kind})
    return {
        "stages": [
            _stage("Applied (TA)", applied, types),
            _stage("Resume shortlisted (RS)", shortlisted, types),
            _stage("Shared with company", shared, types),
            _stage("Final selects", selects, types),
        ],
        "batches": [
            {"job": sheet.get("job", ""), "batch": number,
             "stages": [_stage(code, batch.get(code), types) for code in ("TA", "RS", "SP")]}
            for sheet in internal for number, batch in sorted(sheet["batches"].items())
        ],
        "selects": sorted(final, key=lambda p: p["name"].lower()),
        "rounds": [
            {"name": t["name"].strip(), "profiles": len(t["candidates"]),
             "rounds": [{"name": r, "counts": c} for r, c in zip(t["rounds"], t["counts"]) if c]}
            for sheet in company for t in sheet["tabs"]
        ],
    }
