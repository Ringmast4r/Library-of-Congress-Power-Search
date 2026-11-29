"""One-file windowed launcher. No venv, no project tree."""
from __future__ import annotations

import multiprocessing
import os
import sys
import traceback
from pathlib import Path


def _bootlog(msg: str) -> None:
    try:
        folder = os.path.join(os.environ.get("LOCALAPPDATA", "."), "LOCPowerSearch")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "boot.log"), "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception:
        pass


_bootlog("boot frozen=%s exe=%s" % (getattr(sys, "frozen", False), sys.executable))
multiprocessing.freeze_support()
_bootlog("freeze_support ok")

if getattr(sys, "frozen", False):
    meipass = Path(getattr(sys, "_MEIPASS", ""))
    if str(meipass) and str(meipass) not in sys.path:
        sys.path.insert(0, str(meipass))
else:
    root = Path(__file__).resolve().parents[1]
    src = root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def _fail(exc: BaseException) -> None:
    text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    try:
        from locsearch.log import write_log
        from locsearch.paths import LOG_PATH
        write_log("FATAL\n" + text)
        loc = str(LOG_PATH)
    except Exception:
        loc = ""
        text = str(exc)
    try:
        import ctypes
        msg = str(exc)
        if loc:
            msg += "\n\nLog: " + loc
        ctypes.windll.user32.MessageBoxW(0, msg, "LOC Power Search failed", 0x10)
    except Exception:
        pass


if __name__ == "__main__":
    try:
        from locsearch.log import tee_stdio, write_log
        from locsearch.paths import BUNDLE, PUBLIC, ROOT
        from locsearch.shellutil import set_process_appid

        set_process_appid()
        tee_stdio()
        write_log(
            "start frozen=%s exe=%s root=%s bundle=%s public=%s"
            % (
                getattr(sys, "frozen", False),
                sys.executable,
                ROOT,
                BUNDLE,
                PUBLIC.is_dir(),
            )
        )
        from locsearch.__main__ import main

        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:
        _fail(exc)
        raise
