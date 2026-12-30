from datetime import date

import mongomock
import pytest

from app import db as dbmod
from app.analysis import companysheet, funnel, people, snapshot, worklog
from app.config import settings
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


def test_pages_read_the_saved_copy_and_a_failed_sync_keeps_it(monkeypatch):
    columns = ["Date & time", "Job ID", "Company Name", "Openings", "Internal Sheets", "Company Sheet"]
    link = "https://docs.google.com/spreadsheets/d/"
    log = worklog.table("Shortlisting", [columns, ["Oct 1, 2026", "a", "Acme", "9", link + "old", ""],
                                         ["Dec 1, 2026", "b", "Acme - Java", "2", link + "new", ""]])
    ta = worklog.table("TA", [["9000000001", "https://r/1"]])
    broken = []

    def load(url):
        if url in broken:
            raise worklog.WorkLogError("Could not open the sheet.")
        return [ta] if url.startswith(link) else [log]

    monkeypatch.setattr(settings, "work_log_sheet_url", "the-work-log")
    monkeypatch.setattr(worklog, "load", load)
    db = mongomock.MongoClient().analytics
    dbmod.set_db(db)
    try:
        snapshot.sync(db)
        monkeypatch.setattr(worklog, "load", lambda url: (_ for _ in ()).throw(AssertionError("read Google")))
        assert router.company("Acme", since=date(2026, 11, 19))["stages"][0]["total"] == 1
        assert router.jobs(since=date(2026, 12, 2)) == []
        assert [j["job"] for j in router.jobs(month="2026-10")] == ["a"]
        assert router.students(month="2026-12")["total"] == 1
        assert router.students(month="2026-09")["total"] == 0
        assert [j["months"] for j in router.jobs()] == [["2026-12"], ["2026-10"]]

        broken.append(link + "new")
        monkeypatch.setattr(worklog, "load", load)
        snapshot.sync(db)
        assert snapshot.status(db)["failed"][0].endswith("Could not open the sheet.")
        assert router.company("Acme", job="b")["stages"][0]["total"] == 1  # last saved copy
    finally:
        dbmod.set_db(None)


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
        ["Dec 2, 2026", "web", "Acme - Web", link + "w", link + "c"],
        ["Jan 2, 2027", "web", "Acme - Web", link + "w", link + "c"]])
    sheets = {
        "j": [worklog.table("TA", [["9000000001", "https://r/1"]])],
        "w": [worklog.table("TA", [["9000000002", "https://r/2"]])],
        "c": [worklog.table("JD-1", [["Full Name", "Mobile Number", "Final Status"],
                                     ["Asha", "9000000001", "Hired"], ["Ravi", "9000000002", ""]])],
    }
    monkeypatch.setattr(worklog, "load", lambda url: sheets.get(url.rsplit("/", 1)[-1], [log]))
    db = mongomock.MongoClient().analytics
    dbmod.set_db(db)
    snapshot.sync(db)
    assert [j["job"] for j in router.jobs()] == ["web", "java"]  # newest row first
    java = router.company("Acme", job="java")
    web = router.company("Acme", job="web")
    assert [s["total"] for s in java["stages"]] == [1, 0, 1, 1]
    assert [s["total"] for s in web["stages"]] == [1, 0, 1, 0]
    # Each job counts in one month only: the one it first came in.
    assert [j["months"] for j in router.jobs()] == [["2026-12"], ["2026-12"]]
    assert router.jobs(month="2027-01") == []  # web's second row does not make it a January job
    dbmod.set_db(None)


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


def test_students_are_one_row_per_person_across_jobs():
    sheet = lambda *rows: funnel.read_internal([
        worklog.table("TA", [["9000000001", "https://r/1"], ["9000000002", "https://r/2"]]),
        worklog.table("RS", [["9000000001", "https://r/1"]]),
        worklog.table("Applied Users", [["Product", "Phone Number", "Name"], *rows]),
    ])
    company = companysheet.summarise([worklog.table("JD-1", [
        ["Full Name", "Mobile Number", "Final Status"], ["Asha", "9000000001", "Hired"]])])
    rows = people.build([
        {"job": "a", "title": "Acme", "internal": [sheet(["External", "9000000002", "Ravi"])], "company": [company]},
        {"job": "b", "title": "Beta", "internal": [sheet()], "company": []},
    ])
    assert [(p["name"], p["applied"], p["shortlisted"], p["selected"]) for p in rows] == [
        ("Asha", 2, 2, 1), ("Ravi", 2, 0, 0)]
    assert [j["stage"] for j in rows[0]["jobs"]] == ["Selected", "Resume shortlisted"]
    assert rows[1]["type"] == "External"


def test_a_month_leaves_out_other_months_people_from_a_shared_company_sheet(monkeypatch):
    columns = ["Date & time", "Job ID", "Company Name", "Internal Sheets", "Company Sheet"]
    link = "https://docs.google.com/spreadsheets/d/"
    log = worklog.table("Shortlisting", [columns,
        ["Nov 20, 2026", "java", "Acme - Java", link + "j", link + "c"],
        ["Dec 2, 2026", "web", "Acme - Web", link + "w", link + "c"]])
    sheets = {
        "j": [worklog.table("TA", [["9000000001", "https://r/1"]])],
        "w": [worklog.table("TA", [["9000000002", "https://r/2"]])],
        "c": [worklog.table("JD-1", [["Full Name", "Mobile Number", "Final Status"],
                                     ["Asha", "9000000001", "Hired"], ["Ravi", "9000000002", ""]])],
    }
    monkeypatch.setattr(worklog, "load", lambda url: sheets.get(url.rsplit("/", 1)[-1], [log]))
    dbmod.set_db(mongomock.MongoClient().analytics)
    snapshot.sync(dbmod.get_db())
    totals = lambda **kw: [s["total"] for s in router.company("Acme", **kw)["stages"]]
    assert totals()[2:] == [2, 1]
    assert totals(month="2026-11")[2:] == [1, 1]
    assert totals(month="2026-12")[2:] == [1, 0]
    dbmod.set_db(None)


def test_a_link_only_row_is_not_counted_as_a_second_person():
    link, common = "https://drive.example/resume-1", "https://company.example/job"
    tabs = [
        {"name": "TA", "columns": ["9876543210", link], "rows": [["9876543211", common], ["9876543212", common]]},
        {"name": "RS", "columns": [link], "rows": [[common]]},
    ]
    data = funnel.read_internal(tabs)
    assert data["applied"] == {"9876543210", "9876543211", "9876543212"}
    # The link used by two mobiles cannot be matched to either, so it stays on its own.
    assert data["shortlisted"] == {"9876543210", common}


def test_dates_read_in_either_order():
    from app.routers.funnel import _date

    assert _date("Nov 19, 2026") == _date("19 Nov 2026") == _date("19-Nov-2026 14:30")
    assert _date("soon").year == 1


def test_academy_is_read_from_cells_and_from_other_jobs_sheets():
    tabs = [{"name": "TA", "columns": ["9876543210", "CCBP_ACADEMY_SMART"], "rows": [["9876543211", ""]]}]
    data = funnel.read_internal(tabs)
    assert data["products"] == {"9876543210": {"CCBP_ACADEMY_SMART"}}
    built = funnel.build([data], [], {"9876543211": {"CCBP_ACADEMY_GENIUS"}})
    assert built["stages"][0]["split"]["Academy"] == 2


def test_each_tab_is_shown_on_its_own_and_one_can_be_chosen(monkeypatch):
    link = "https://docs.google.com/spreadsheets/d/"
    log = worklog.table("Shortlisting", [
        ["Date & time", "Company Name", "Job ID", "Internal Sheets", "Company Sheet"],
        ["Dec 23, 2026", "Acme", "web", "", link + "company"],
    ])
    tab = lambda name, *mobiles: worklog.table(name, [["Name", "Mobile"], *[["x", m] for m in mobiles]])
    sheets = {"company": [tab("QA", "9000000001"), tab("React", "9000000002", "9000000003")]}
    monkeypatch.setattr(settings, "work_log_sheet_url", "the-work-log")
    monkeypatch.setattr(worklog, "load", lambda url: sheets.get(url.rsplit("/", 1)[-1], [log]))
    dbmod.set_db(mongomock.MongoClient().analytics)
    try:
        snapshot.sync(dbmod.get_db())
        read = lambda: router.company("Acme", job="web")
        shown = lambda: [(t["name"], t["shared"]["total"], t["counted"]) for t in read()["tabs"]]
        assert shown() == [("QA", 1, 1), ("React", 2, 2)]
        assert read()["stages"][2]["total"] == 3
        router.choose_tabs(router.TabChoice(job="web", tabs=["React"]))
        assert shown() == [("QA", 1, 0), ("React", 2, 2)]
        assert read()["stages"][2]["total"] == 2
        router.choose_tabs(router.TabChoice(job="web", tabs=[]))
        assert read()["stages"][2]["total"] == 3
    finally:
        dbmod.set_db(None)


def test_filters_use_the_newest_filled_cell_of_a_job():
    row = lambda date_, job, status, pc: {"Date & time": date_, "Job ID": job, "company": "Acme",
                                          "Company Name": "Acme", "Company Status": status, "PC": pc}
    rows = [row("Dec 1, 2026", "a", "Yet to start", "Asha"), row("Dec 9, 2026", "a", "Hiring in Progess", ""),
            row("Dec 2, 2026", "b", "Hiring Done", "Ravi")]
    jobs = lambda **wanted: {r["Job ID"] for r in router._matching(rows, **wanted)}
    assert jobs(status="Hiring in Progress") == {"a"}
    assert jobs(status="Yet to start") == set()
    assert jobs(status="Hiring Done", pc="Ravi") == {"b"}
    assert jobs(pc="Asha") == {"a"}


def test_insights_flag_jobs_that_need_follow_up(monkeypatch):
    link = "https://docs.google.com/spreadsheets/d/"
    log = worklog.table("Shortlisting", [
        ["Date & time", "Company Name", "Job ID", "Internal Sheets", "Company Sheet", "Openings", "Selects",
         "Company Status", "Tech Stack"],
        ["Dec 1, 2026", "Acme", "web", "", link + "company", "5", "2", "Yet to start", "React js, Kindly check hubspot"],
    ])
    sheets = {"company": [worklog.table("JD-1", [["Name", "Mobile", "TR Round 1"], ["x", "9000000001", "No Show"],
                                                  ["y", "9000000002", "Selected"]])]}
    monkeypatch.setattr(settings, "work_log_sheet_url", "the-work-log")
    monkeypatch.setattr(worklog, "load", lambda url: sheets.get(url.rsplit("/", 1)[-1], [log]))
    dbmod.set_db(mongomock.MongoClient().analytics)
    try:
        snapshot.sync(dbmod.get_db())
        found = router.insights()
        assert found["attention"][0]["issues"] == ["Fewer profiles shared than openings",
                                                   "Work log says 2 selects, company sheet 0"]
        assert found["rounds"] == [{"name": "Technical", "cleared": 1, "rejected": 0, "no_show": 1, "waiting": 0}]
        assert [(s["name"], s["includes"]) for s in found["skills"]] == [("Frontend", ["React js"])]
        assert router.insights(status="Hiring Done")["jobs"] == 0
    finally:
        dbmod.set_db(None)


def test_skills_filter_jobs_and_suggest_students(monkeypatch):
    link = "https://docs.google.com/spreadsheets/d/"
    log = worklog.table("Shortlisting", [
        ["Date & time", "Company Name", "Job ID", "Internal Sheets", "Company Sheet", "Tech Stack"],
        ["Dec 1, 2026", "Acme", "old", link + "old", "", "React js, GenA"],
        ["Dec 9, 2026", "Beta", "new", link + "new", "", "React js, GenAI, Java"],
    ])
    tabs = lambda *mobiles: [worklog.table(code, [[m, "https://r/" + m] for m in mobiles]) for code in ("TA", "RS")]
    sheets = {"old": tabs("9000000001", "9000000002"), "new": tabs("9000000002")}
    monkeypatch.setattr(settings, "work_log_sheet_url", "the-work-log")
    monkeypatch.setattr(worklog, "load", lambda url: sheets.get(url.rsplit("/", 1)[-1], [log]))
    dbmod.set_db(mongomock.MongoClient().analytics)
    router._people.clear()
    try:
        snapshot.sync(dbmod.get_db())
        assert [j["job"] for j in router.jobs(skill="Java")] == ["new"]
        assert router.options()["skills"] == ["Frontend", "Gen AI", "Java"]
        found = router.match("new")
        # 9000000002 already applied to this job.
        assert [(p["mobile"], p["matched"]) for p in found["items"]] == [("9000000001", ["React js", "GenAI"])]
    finally:
        dbmod.set_db(None)


def test_students_can_be_listed_by_stage_and_failed_round():
    person = lambda mobile, *rounds: {"name": mobile, "mobile": mobile, "resume": "", "rounds": list(rounds)}
    tab = {"name": "JD-1", "rounds": ["TR Round 1", "HR Round"], "counts": [],
           "candidates": [person("9000000001", "Selected", "Rejected"), person("9000000002", "No Show", ""),
                          person("9000000003", "", ""), person("9000000004", "Selected", "")]}
    internal = {"applied": {"9000000001", "9000000002", "9000000003", "9000000004", "9000000005"},
                "shortlisted": {"9000000001"}, "batches": {}, "products": {}, "names": {}}
    found = {p["mobile"][-1]: p for p in people.build(
        [{"job": "a", "title": "Acme", "skills": ["Frontend"], "internal": [internal], "company": [{"tabs": [tab]}]}])}
    result = lambda key: (found[key]["jobs"][0]["result"], found[key]["jobs"][0]["round"])
    assert [result(k) for k in "12345"] == [("Rejected", "HR"), ("No Show", "Technical"), ("No result yet", ""),
                                            ("In process", ""), ("", "")]
    assert found["1"]["rejected"] == 1 and found["1"]["jobs"][0]["skills"] == ["Frontend"]
    names = lambda show: sorted(k for k, p in found.items() if people.FILTERS[show](p))
    assert names("never_shortlisted") == ["5"]
    assert names("rejected") == ["1"] and names("no_show") == ["2"] and names("waiting") == ["3"]


def test_students_can_be_ranked_and_limited_to_recent_activity(monkeypatch):
    from datetime import timedelta
    day = lambda ago: (date.today() - timedelta(days=ago)).strftime("%b %d, %Y")
    link = "https://docs.google.com/spreadsheets/d/"
    log = worklog.table("Shortlisting", [
        ["Date & time", "Company Name", "Job ID", "Internal Sheets", "Company Sheet", "Tech Stack", "PC", "Openings"],
        [day(40), "Acme", "old", link + "old", link + "co", "Java", "Asha", "2"],
        [day(3), "Beta", "new", link + "new", "", "Java", "Asha", "3"],
    ])
    tabs = lambda applied, short: [worklog.table("TA", [[m, "https://r/" + m] for m in applied]),
                                   worklog.table("RS", [[m, "https://r/" + m] for m in short])]
    sheets = {"old": tabs(["9000000001", "9000000002"], ["9000000001", "9000000002"]),
              "new": tabs(["9000000002", "9000000003"], []),
              "co": [worklog.table("JD-1", [["Name", "Mobile", "TR Round 1", "HR Round"],
                                            ["a", "9000000001", "Selected", "Rejected"], ["b", "9000000002", "", ""]])]}
    monkeypatch.setattr(settings, "work_log_sheet_url", "the-work-log")
    monkeypatch.setattr(worklog, "load", lambda url: sheets.get(url.rsplit("/", 1)[-1], [log]))
    dbmod.set_db(mongomock.MongoClient().analytics)
    router._people.clear()
    try:
        snapshot.sync(dbmod.get_db())
        mobiles = lambda **kw: [p["mobile"][-1] for p in router.students(**kw)["items"]]
        assert mobiles(sort="prospects", show="prospects") == ["1", "2"]  # 1 cleared a round
        assert sorted(mobiles(active_days=10)) == ["2", "3"]
        assert mobiles(sort="recent")[-1] == "1"
        found = router.insights()
        java = found["skills"][0]
        assert (java["recent"], java["open"], sum(java["ready"].values())) == (1, 5, 2)
        assert found["team"]["pc"] == [{"name": "Asha", "jobs": 2, "openings": 5, "selects": 0, "follow_up": 1}]
        assert [p["mobile"][-1] for p in found["prospects"]] == ["1", "2"]
        assert [w["jobs"] for w in found["weeks"]] == [1, 1]
    finally:
        dbmod.set_db(None)


def _synced(monkeypatch, rows, sheets):
    """A synced database from Shortlisting rows (heading first) and link name -> tabs."""
    log = [worklog.table("Shortlisting", rows)]
    monkeypatch.setattr(settings, "work_log_sheet_url", "the-work-log")
    monkeypatch.setattr(worklog, "load", lambda url: sheets.get(url.rsplit("/", 1)[-1], log))
    dbmod.set_db(mongomock.MongoClient().analytics)
    router._people.clear()
    snapshot.sync(dbmod.get_db())
    return dbmod.get_db()


HEAD = ["Date & time", "Company Name", "Job ID", "Internal Sheets", "Company Sheet", "Tech Stack"]
LINK = "https://docs.google.com/spreadsheets/d/"


def _candidates(name, *rows):
    return worklog.table(name, [["Name", "Mobile", "Resume", "TR Round 1", "Final Status"], *rows])


def test_a_renamed_tab_or_column_does_not_wipe_the_saved_sheets(monkeypatch):
    sheets = {"co": [_candidates("JD-1", ["a", "9000000001", "", "", ""])]}
    try:
        db = _synced(monkeypatch, [HEAD, ["Dec 1, 2026", "Acme", "a", "", LINK + "co", ""]], sheets)
        renamed = [[h.replace("Company Sheet", "Client Sheet") for h in HEAD], ["Dec 1, 2026", "Acme", "a", "", LINK + "co", ""]]
        for tab in (worklog.table("Shortlisting (old)", [HEAD]), worklog.table("Shortlisting", renamed)):
            monkeypatch.setattr(worklog, "load", lambda url: [tab])
            with pytest.raises(worklog.WorkLogError, match="Nothing was changed"):
                snapshot.sync(db)
            assert router.company("Acme", job="a")["stages"][2]["total"] == 1
    finally:
        dbmod.set_db(None)


def test_someone_placed_in_another_job_is_not_listed_as_unplaced(monkeypatch):
    short = lambda *mobiles: [worklog.table(c, [[m, "https://r/" + m] for m in mobiles]) for c in ("TA", "RS")]
    sheets = {"java": short("9000000001", "9000000002"), "web": short("9000000001"),
              "new": short("9000000003"),
              "co": [_candidates("JD-1", ["a", "9000000001", "", "Selected", "Selected"])]}
    try:
        _synced(monkeypatch, [HEAD, ["Dec 1, 2026", "Acme", "java", LINK + "java", "", "Java"],
                              ["Dec 2, 2026", "Beta", "web", LINK + "web", LINK + "co", "React"],
                              ["Dec 3, 2026", "Cee", "new", LINK + "new", "", "Java"]], sheets)
        listed = lambda **k: [p["mobile"] for p in router.students(**k)["items"]]
        assert listed(show="prospects", skill="Java") == ["9000000002", "9000000003"]
        assert "9000000001" in listed(show="shortlisted", skill="Java")
        assert "9000000001" not in listed(show="shortlisted", skill="Java", unplaced=True)
        assert [p["mobile"] for p in router.match("new")["items"]] == ["9000000002"]
        assert router.insights(skill="Java")["skills"][0]["ready"]["Not recorded"] == 2
    finally:
        dbmod.set_db(None)


def test_a_chosen_tab_that_is_gone_is_reported(monkeypatch):
    sheets = {"co": [_candidates("QA", ["a", "9000000001", "", "", ""]),
                     _candidates("React", ["b", "9000000002", "", "", ""], ["c", "9000000003", "", "", ""]),
                     worklog.table("Notes", [["hello"]])]}
    try:
        db = _synced(monkeypatch, [HEAD, ["Dec 1, 2026", "Acme", "a", "", LINK + "co", ""]], sheets)
        router.choose_tabs(router.TabChoice(job="a", tabs=["QA", "React"]))
        read = lambda: router.company("Acme", job="a")
        assert read()["stages"][2]["total"] == 3 and any("Notes" in n for n in read()["notes"])
        sheets["co"][1]["name"] = "React new"
        snapshot.sync(db)
        assert read()["stages"][2]["total"] == 1 and any("no longer has the React tab" in p for p in read()["problems"])
        sheets["co"][0]["name"] = "QA new"
        snapshot.sync(db)
        assert read()["stages"][2]["total"] == 3 and any("usual rules" in p for p in read()["problems"])
    finally:
        dbmod.set_db(None)


def test_unusual_company_sheet_cells():
    tabs = [_candidates("JD-1", ["a", "#ERROR!", "https://r/a", "", "Selected"], ["b", "#ERROR!", "https://r/b", "", ""]),
            _candidates("Not Selected", ["c", "9000000003", "", "", ""]),
            _candidates("Selected Candidates", ["d", "9000000004", "", "", ""])]
    out = funnel.build([], [companysheet.summarise(tabs)])
    assert [s["total"] for s in out["stages"][2:]] == [3, 2]  # a, b and c shared; a and d selected
    assert {p["name"] for p in out["selects"]} == {"a", "d"}


def test_extreme_filter_values_do_not_break_the_list(monkeypatch):
    try:
        _synced(monkeypatch, [HEAD, ["soon", "Acme", "a", LINK + "in", "", ""], ["2026-12-01", "Beta", "b", LINK + "in", "", ""]],
                {"in": [worklog.table("TA", [["9000000001", "https://r/1"]])]})
        assert router.students(active_days=10**9)["total"] == 1
        assert router.students(skip=-5, limit=-1)["items"] == []
        assert [j["job"] for j in router.jobs(since=date(2026, 11, 19))] == ["b"]
        assert router.undated() == ['Acme: the date "soon" could not be read']
    finally:
        dbmod.set_db(None)


def test_a_students_jobs_are_listed_furthest_first():
    sheet = lambda short: {"applied": {"9000000001"}, "shortlisted": {"9000000001"} if short else set(), "batches": {}, "products": {}, "names": {}}
    job = lambda name, day, short: {"job": name, "title": name, "date": day, "internal": [sheet(short)], "company": []}
    found = people.build([job("a", "2026-12-01", False), job("b", "2026-12-02", True), job("c", "2026-12-09", False)])
    assert [j["job"] for j in found[0]["jobs"]] == ["b", "c", "a"]
