#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Start the independent xiuxian-multi ASGI application."""

import uvicorn
from dotenv import load_dotenv

from pathlib import Path

load_dotenv(Path(__file__).resolve().parent / ".env")

from app.settings import load_settings


if __name__ == "__main__":
    settings = load_settings()
    uvicorn.run("app.main:app", host=settings.web_host,
                port=settings.web_port, workers=1)
