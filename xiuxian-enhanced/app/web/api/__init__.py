# -*- coding: utf-8 -*-
"""JSON API used by the Vue frontend during the staged migration."""

from fastapi import APIRouter

from .auth import router as auth_router
from .config import router as config_router
from .lists import router as lists_router
from .status import router as status_router
from .operations import router as operations_router
from .users_audit import router as users_audit_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(status_router)
router.include_router(config_router)
router.include_router(lists_router)
router.include_router(operations_router)
router.include_router(users_audit_router)
