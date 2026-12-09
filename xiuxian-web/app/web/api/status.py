# -*- coding: utf-8 -*-
"""Read-only runtime status endpoint for the Vue frontend transition."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ...web.deps import get_db
from .common import current_user, success

router = APIRouter(tags=["status"])


@router.get("/api/v1/status")
def status(request: Request, db: Session = Depends(get_db),
           user=Depends(current_user)):
    runtime = request.app.state.control.runtime
    data = runtime.get_status() if runtime else {"online": False, "stopped": True}
    data["config_version"] = request.app.state.config.get_version(db)
    data["active_operation_ids"] = [
        operation_id for operation_id, operation
        in getattr(request.app.state, "api_operations", {}).items()
        if operation["status"] in {"queued", "running"}
    ]
    return success(data)
