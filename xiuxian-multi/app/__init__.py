"""Independent multi-account console application."""

from pathlib import Path

__version__ = (
    Path(__file__).resolve().parents[1] / "RELEASE"
).read_text(encoding="utf-8").strip()
