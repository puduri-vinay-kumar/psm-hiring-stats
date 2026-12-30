from fastapi import APIRouter, Depends

from ..analysis import snapshot, worklog
from ..auth import editor, viewer
from ..db import get_db
from .funnel import undated

router = APIRouter(prefix="/api/v1/sync", tags=["sync"])


def _status() -> dict:
    try:
        rows = undated()
    except worklog.WorkLogError:  # nothing synced yet
        rows = []
    return {**snapshot.status(get_db()), "undated": rows}


@router.get("", dependencies=[Depends(viewer)])
def status():
    return _status()


@router.post("", dependencies=[Depends(editor)])
def start():
    snapshot.start(get_db())
    return _status()
