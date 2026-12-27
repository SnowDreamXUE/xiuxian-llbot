
"""修仙挂机服务。"""

from pathlib import Path

__version__ = (
    Path(__file__).resolve().parents[1] / "RELEASE"
).read_text(encoding="utf-8").strip()
