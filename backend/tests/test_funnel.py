from datetime import date

import pytest
from fastapi import HTTPException

from app.analysis import companysheet, funnel, worklog
from app.routers import funnel as router


def test_student_type_mapping():
    assert funnel.student_type({"CCBP_ACADEMY_SMART"}) == "Academy"
    assert funnel.student_type({"INTENSIVE_COLLEGE_PLUS"}) == "Intensive"
    assert funnel.student_type({"External", "CCBP_INTENSIVE"}) == "Intensive"
    assert funnel.student_type({"INTENSIVE_OFFLINE"}) is None
    assert funnel.student_type(set()) == "Not recorded"


def test_funnel_from_applied_to_selects():
    internal = funnel.read_internal([
        worklog.table("TA", [["9000000001", "https://r/1"], ["9000000002", "https://r/2"],
                             ["9000000003", "https://r/3"], ["9000000004", "https://r/4"]]),
        worklog.table("RS", [["Mobile Number", "Resume", "Priority"], ["9000000001", "https://r/1", "P1"]]),
        worklog.table("Applied Users", [["Product", "Phone Number"], ["CCBP_ACADEMY_EDGE", "9000000001"],
                                        ["External", "9000000002"], ["CCBP_INTENSIVE_OFFLINE", "9000000003"]]),
    ])
    company = companysheet.summarise([worklog.table("JD-1", [
        ["Full Name", "Mobile Number", "Final Status"], ["Asha", "9000000001", "Selected"]])])
    out = funnel.build([internal], [company])
    assert [s["total"] for s in out["stages"]] == [3, 1, 1, 1]  # the offline student is left out
    assert out["stages"][0]["split"] == {"Academy": 1, "Intensive": 0, "External": 1, "Not recorded": 1}
    assert out["selects"] == [{"name": "Asha", "mobile": "9000000001", "type": "Academy"}]


def test_funnel_without_sheets_has_no_counts():
    assert [s["total"] for s in funnel.build([], [])["stages"]] == [None] * 4


def test_company_endpoint_filters_by_date_and_reports_rate_limit(monkeypatch):
    columns = ["Date & time", "Job ID", "Company Name", "Openings", "Internal Sheets", "Company Sheet"]
    link = "https://docs.google.com/spreadsheets/d/"
    log = worklog.table("Shortlisting", [columns, ["Oct 1, 2026", "a", "Acme", "9", link + "old", ""],
                                         ["Dec 1, 2026", "b", "Acme - Java", "2", link + "new", ""]])

    def load(url):
        if url.endswith("new"):
            raise worklog.RateLimited("Google is limiting requests.")
        return [log]

    monkeypatch.setattr(worklog, "load", load)
    router._rows_cache.clear()
    router._cache.clear()
    with pytest.raises(HTTPException) as error:
        router.company("Acme", since=date(2026, 11, 19))
    assert error.value.status_code == 429
    assert router.jobs(since=date(2026, 12, 2)) == []
    router._rows_cache.clear()


def test_numbered_tabs_are_batches_counted_once_overall():
    sheet = funnel.read_internal([
        worklog.table("TA", [["9000000001", "https://r/1"]]),
        worklog.table("TA2", [["9000000001", "https://r/1"], ["9000000002", "https://r/2"]]),
        worklog.table("RS_B2", [["9000000002", "https://r/2"]]),
        worklog.table("SP2", [["9000000002", "https://r/2"]]),
        worklog.table("tool2", [["9000000009", "https://r/9"]]),
    ])
    out = funnel.build([sheet], [])
    assert out["stages"][0]["total"] == 2  # one person is in both TA and TA2
    assert [(b["batch"], [s["total"] for s in b["stages"]]) for b in out["batches"]] == [
        (1, [1, None, None]), (2, [2, 1, 1])]


def test_jobs_are_split_by_job_id_even_with_a_shared_company_sheet(monkeypatch):
    columns = ["Date & time", "Job ID", "Company Name", "Internal Sheets", "Company Sheet"]
    link = "https://docs.google.com/spreadsheets/d/"
    log = worklog.table("Shortlisting", [columns,
        ["Dec 1, 2026", "java", "Acme - Java", link + "j", link + "c"],
        ["Dec 5, 2026", "java", "Acme - Java", link + "j", link + "c"],
        ["Dec 2, 2026", "web", "Acme - Web", link + "w", link + "c"]])
    sheets = {
        "j": [worklog.table("TA", [["9000000001", "https://r/1"]])],
        "w": [worklog.table("TA", [["9000000002", "https://r/2"]])],
        "c": [worklog.table("JD-1", [["Full Name", "Mobile Number", "Final Status"],
                                     ["Asha", "9000000001", "Hired"], ["Ravi", "9000000002", ""]])],
    }
    monkeypatch.setattr(worklog, "load", lambda url: sheets.get(url.rsplit("/", 1)[-1], [log]))
    router._rows_cache.clear()
    router._cache.clear()
    assert [j["job"] for j in router.jobs()] == ["java", "web"]
    java = router.company("Acme", job="java")
    web = router.company("Acme", job="web")
    assert [s["total"] for s in java["stages"]] == [1, 0, 1, 1]
    assert [s["total"] for s in web["stages"]] == [1, 0, 1, 0]
    router._rows_cache.clear()
    router._cache.clear()


def test_shared_company_sheet_tabs_follow_the_job_role():
    person = lambda mobile: {"name": mobile, "mobile": mobile, "resume": "", "rounds": []}
    tab = lambda name, *mobiles: {"name": name, "rounds": [], "counts": [], "candidates": [person(m) for m in mobiles]}
    sheet = {"tabs": [tab("Java", "1"), tab("Java Batch 2", "2"), tab("Angular", "3", "4"), tab("Selected Candidates", "1")]}
    java = {"Company Name": "Acme - Java"}
    angular = {"Company Name": "Acme - Angular"}
    second_angular = {"Company Name": "Acme", "Tech Stack": "Angular, CSS"}
    names = lambda part: [(t["name"], [p["mobile"] for p in t["candidates"]]) for t in part["tabs"]]

    part, _ = router._job_part(sheet, java, [angular], None)
    assert names(part) == [("Java", ["1"]), ("Java Batch 2", ["2"])]  # earlier rounds included
    part, _ = router._job_part(sheet, angular, [java, second_angular], {"3"})
    assert names(part) == [("Angular", ["3"])]
    assert router._job_part(sheet, angular, [second_angular], None)[0] is None

    first, _ = router._job_part(sheet, angular, [second_angular], {"3"}, later={"4"})
    assert names(first) == [("Angular", ["3"])]
    first, _ = router._job_part(sheet, angular, [second_angular], set(), later=set())
    assert names(first) == [("Angular", ["3", "4"])]  # nobody is lost
