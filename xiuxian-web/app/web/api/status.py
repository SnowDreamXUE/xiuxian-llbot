# -*- coding: utf-8 -*-
"""Read-only runtime status endpoint for the Vue frontend transition."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...web.deps import get_db
from ...models.orm import RuntimeEvent
from .common import current_user, success

router = APIRouter(tags=["status"])


@router.get("/api/status")
@router.get("/api/v1/status")
async def status(request: Request, db: Session = Depends(get_db),
           user=Depends(current_user)):
    runtime = request.app.state.control.runtime
    data = runtime.get_status() if runtime else {
        "online": False, "stopped": True, "daily_panel": {"state": "unavailable"},
        "runtime_switches": {}, "recent_errors": [], "operations": {},
    }
    data["config_version"] = request.app.state.config.get_version(db)
    data["active_operation_ids"] = [
        operation_id for operation_id, operation
        in request.app.state.control.operations.items()
        if operation["status"] in {"queued", "running"}
    ]
    events = db.scalars(select(RuntimeEvent).order_by(RuntimeEvent.id.desc()).limit(20))
    data["recent_events"] = [
        {"id": event.id, "kind": event.kind, "summary": event.summary,
         "created_at": event.created_at.isoformat()} for event in events
    ]
    return success(data)
