"""The app's own window (Edge WebView2 through pywebview). The page is loaded straight from the files
inside the EXE (a file:/// address) and talks to the engine through pywebview's bridge: no web server,
no port."""
from __future__ import annotations

import os
import threading

from locsearch import __app_name__
from locsearch import server as _server
from locsearch.config import load_config
from locsearch.paths import ROOT
from locsearch.log import write_log
from locsearch.shellutil import (
    WINDOW_TITLE,
    apply_window_icon,
    bring_to_front,
    icon_file,
    on_show_request,
    restore_existing,
    set_process_appid,
    shortcut_icon_file,
)


def run_window() -> None:
    set_process_appid()
    if restore_existing():
        return
    _server.boot()
    url = _server.page_url()
    ico = icon_file()
    write_log("host window " + url + " icon=" + str(ico))
    try:
        import webview
    except Exception as e:
        write_log("webview import failed: " + str(e))
        _no_webview(str(e))
        return

    def after():
        def retry(n=0):
            apply_window_icon(WINDOW_TITLE)
            if n < 8:
                threading.Timer(0.4, lambda: retry(n + 1)).start()

        retry()

    window = webview.create_window(
        WINDOW_TITLE,
        url,
        js_api=_server.Bridge(),
        width=1320,
        height=880,
        min_size=(940, 600),
        background_color="#131313" if load_config().get("theme") == "dark" else "#ffffff",
        text_select=True,
    )

    _server.WINDOW = window  # the Save dialog for CSV export

    # Tray: the globe on its white tile, the same as the Desktop / Start Menu shortcuts. Closing the
    # window parks the app there; Exit lives in the tray menu.
    tray = None
    hidden = {"told": False, "quitting": False}

    def show():
        try:
            window.show()
            window.restore()
        except Exception as e:
            write_log("tray open failed: " + str(e))
        apply_window_icon(WINDOW_TITLE)
        bring_to_front()

    def quit_app():
        # pywebview fires the same closing event for destroy() as for the window's X button, so
        # without this flag on_closing hid the window again and tray Exit never exited
        if hidden["quitting"]:
            return
        hidden["quitting"] = True
        write_log("exiting")
        if tray is not None:
            tray.close()  # the tray icon goes now, not when the process ends
        try:
            window.destroy()
        except Exception as e:
            write_log("tray exit failed: " + str(e))
        watchdog = threading.Timer(3.0, _hard_exit)  # the process never outlives Exit
        watchdog.daemon = True
        watchdog.start()

    # A later launch (the shortcut clicked again) signals this instance instead of starting a second
    # one; the window comes back through the same code as the tray's Open.
    on_show_request(show)
    # A rebuild asks the running copy to quit this way first (the tray's Exit, posted to the tray
    # window), so its tray icon is removed cleanly instead of being left behind by a forced kill.
    _server.QUIT_HOOK = quit_app

    def on_closing():
        # Settings: close to tray, or close the application. Read on every close.
        close_to_tray = load_config().get("close") != "quit"
        if hidden["quitting"]:
            return True
        if tray is None or not tray.ok or not close_to_tray:
            hidden["quitting"] = True
            if tray is not None:
                tray.close()
            return True
        threading.Timer(0.05, window.hide).start()
        if not hidden["told"]:
            hidden["told"] = True
            tray.balloon(
                "Still running",
                "LOC Power Search is in the tray. Right-click the ibis to open or exit.",
            )
        write_log("hidden to tray")
        return False

    try:
        from locsearch.tray import Tray

        tray = Tray(shortcut_icon_file(), on_open=show, on_exit=quit_app)
        write_log("tray " + ("ok" if tray.ok else "failed: " + tray.error) + " icon=" + str(shortcut_icon_file()))
    except Exception as e:
        write_log("tray unavailable: " + str(e))
        tray = None
    window.events.closing += on_closing

    try:
        # not private: the page remembers the last search, the view and whether the rail is hidden
        webview.start(
            after,
            gui="edgechromium",
            icon=str(ico) if ico.is_file() else None,
            private_mode=False,
            storage_path=str(ROOT / "webview"),
        )
    except Exception as e:
        write_log("webview.start failed: " + str(e))
        _no_webview(str(e))
    finally:
        if tray is not None:
            tray.close()


def _hard_exit() -> None:
    write_log("watchdog: forcing exit")
    os._exit(0)


def _no_webview(why: str) -> None:
    """No Edge WebView2 on this PC: say so in a plain window instead of failing silently."""
    import tkinter as tk

    root = tk.Tk()
    root.title(WINDOW_TITLE)
    root.geometry("520x150")
    root.configure(bg="#FFFFFF")
    ico = icon_file()
    if ico.is_file() and ico.suffix.lower() == ".ico":
        try:
            root.iconbitmap(default=str(ico))
            root.iconbitmap(str(ico))
        except Exception:
            pass
    tk.Label(
        root,
        text=__app_name__ + " needs Microsoft Edge WebView2 to draw its window.\n"
        "Install the WebView2 Runtime from Microsoft, then open the app again.\n\n" + why[:200],
        bg="#FFFFFF",
        fg="#000000",
        font=("Segoe UI", 10),
        justify="left",
        wraplength=480,
    ).pack(anchor="w", padx=18, pady=18)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    apply_window_icon(WINDOW_TITLE)
    root.mainloop()
