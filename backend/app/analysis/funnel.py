"""One company's funnel, from applications to final selects, split by student type.

Applied and resume shortlisted come from the TA and RS tabs of its internal sheets; profiles
shared and final selects from its company sheet. The student type comes from the "product"
column in the internal sheets, matched by mobile number.
"""
from __future__ import annotations

import re
from collections import ChainMap

from ..normalize import norm_mobile
from . import companysheet, jobsheet

TYPES = ["Academy", "Intensive", "External", "Not recorded"]
# A product code, recognised in any cell, so tabs without a "product" heading still count.
PRODUCT_CODE = re.compile(r"CCBP_(ACADEMY|INTENSIVE)[A-Z_]*", re.I)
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


def _link_owners(tabs: list[dict]) -> dict:
    """link -> mobile, for links that appear with exactly one mobile anywhere in the sheet."""
    owners: dict = {}
    for tab in tabs:
        for row in [tab["columns"], *tab["rows"]]:
            for person in jobsheet._people({"columns": row, "rows": []}):
                if person["mobile"] and person["resume"]:
                    owners.setdefault(person["resume"], set()).add(person["mobile"])
    return {link: next(iter(found)) for link, found in owners.items() if len(found) == 1}


def read_internal(tabs: list[dict]) -> dict:
    """The mobiles (or links) per batch in the TA, RS and SP tabs, and each mobile's products."""
    batches: dict = {}
    owners = _link_owners(tabs)
    for tab in tabs:
        match = STAGE_TAB.fullmatch(tab["name"].strip())
        if match:
            # A row with only a resume link is the same person as the row where it has a mobile.
            keys = {p["mobile"] or owners.get(p["resume"], p["resume"]) for p in jobsheet._people(tab)}
            batch = batches.setdefault(int(match.group(2) or 1), {})
            batch.setdefault(match.group(1).upper(), set()).update(keys)

    def every(code: str) -> set:
        return set().union(*(b.get(code, set()) for b in batches.values()))

    out: dict = {
        "applied": every("TA"), "shortlisted": every("RS"), "batches": batches, "products": {},
        "missing": [code for code in ("TA", "RS") if not any(code in b for b in batches.values())],
        "names": {},
    }
    listed = every("TA") | every("RS") | every("SP")
    for tab in tabs:
        for row in [tab["columns"], *tab["rows"]]:
            codes = {c.strip().upper() for c in row if PRODUCT_CODE.fullmatch(c.strip())}
            person = jobsheet._people({"columns": row, "rows": []}) if codes else []
            if person and person[0]["mobile"]:
                out["products"].setdefault(person[0]["mobile"], set()).update(codes)
        headings = [h.lower() for h in tab["columns"]]
        mobiles = [i for i, h in enumerate(headings) if re.search(r"mobile|phone", h)]
        if "product" not in headings or not mobiles:
            continue
        product = headings.index("product")
        name = next((i for i, h in enumerate(headings) if re.fullmatch(r"(full |user_?)?name", h)), None)
        for row in tab["rows"]:
            for i in mobiles:
                mobile = norm_mobile(row[i])
                if mobile and row[product]:
                    out["products"].setdefault(mobile, set()).add(row[product])
                if mobile in listed and name is not None and row[name]:
                    out["names"].setdefault(mobile, row[name])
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


def tab_breakdown(sheets: list[dict], counted: list[dict], types: dict) -> list[dict]:
    """Each company sheet tab on its own, so roles sharing a sheet are not mixed.

    sheets: the whole company sheets. counted: what the totals were taken from.
    """
    used = {(s["sheet"], t["name"]): len(t["candidates"]) for s in counted for t in s["tabs"]}
    out = []
    for sheet in sheets:
        for tab in sheet["tabs"]:
            if companysheet.lists_selects(tab["name"]):
                continue  # a list of selects, not a role
            keys = {p["mobile"] or p["resume"] or p["name"] for p in tab["candidates"]}
            out.append({
                "name": tab["name"], "profiles": len(tab["candidates"]),
                "counted": used.get((sheet["sheet"], tab["name"]), 0),
                "shared": _stage("Shared with company", keys, types),
                "selects": _stage("Final selects", companysheet._hired(tab), types),
            })
    return out


def build(internal: list[dict], company: list[dict], known: dict | None = None) -> dict:
    """internal: read_internal() results. company: companysheet.summarise() results.
    known: mobile -> products from every job's internal sheet."""
    # "known" holds every student, so it is looked up in place rather than copied.
    known = known or {}
    own: dict = {}
    for sheet in internal:
        for mobile, products in sheet["products"].items():
            own.setdefault(mobile, set(known.get(mobile, ()))).update(products)
    types = ChainMap(own, known)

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
                    if not companysheet.lists_selects(tab["name"]):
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
