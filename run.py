"""Launch from the project root without installing the package."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
src = ROOT / "src"
if str(src) not in sys.path:
    sys.path.insert(0, str(src))

from locsearch.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
