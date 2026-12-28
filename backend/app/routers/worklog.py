import zipfile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..analysis import companysheet, jobsheet, worklog
from ..auth import viewer
from ..config import settings

router = APIRouter(prefix="/api/v1/worklog", tags=["work log"])


def _tabs() -> list[dict]:
    # Only the configured sheet, and sheets it links to, can be read.
    return worklog.load(settings.work_log_sheet_url)


def _linked_sheet_url(row: int, column: str) -> str:
    tab = next((t for t in _tabs() if t["name"] == "Shortlisting"), None)
    if not tab or column not in tab["columns"] or not 0 <= row < len(tab["rows"]):
        raise worklog.WorkLogError("That row was not found. Refresh the page.")
    link = tab["rows"][row][tab["columns"].index(column)]
    if "docs.google.com/spreadsheets/d/" not in link:
        raise worklog.WorkLogError(f"This row has no link under {column}.")
    return link


@router.get("", dependencies=[Depends(viewer)])
def read():
    try:
        return {"sheet_url": settings.work_log_sheet_url, "tabs": _tabs()}
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/internal/{row}", dependencies=[Depends(viewer)])
def internal_sheet(row: int):
    try:
        return jobsheet.summarise(worklog.load(_linked_sheet_url(row, "Internal Sheets")))
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/company/{row}", dependencies=[Depends(viewer)])
def company_sheet(row: int):
    try:
        return companysheet.summarise(worklog.load(_linked_sheet_url(row, "Company Sheet")))
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/internal", dependencies=[Depends(viewer)])
async def uploaded_sheet(file: UploadFile = File(...)):
    """For private sheets: summarise a downloaded .xlsx copy. Nothing is stored."""
    data = await file.read(worklog.MAX_BYTES + 1)
    if len(data) > worklog.MAX_BYTES:
        raise HTTPException(400, "The file is larger than 10 MB.")
    try:
        return jobsheet.summarise(worklog.parse_xlsx(data))
    except (zipfile.BadZipFile, KeyError) as exc:
        raise HTTPException(400, "Upload an Excel (.xlsx) file.") from exc
    except worklog.WorkLogError as exc:
        raise HTTPException(400, str(exc)) from exc
