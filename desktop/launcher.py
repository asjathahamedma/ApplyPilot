import ctypes
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlencode

import uvicorn

from backend.app.config import settings
from backend.app.main import create_app


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
WEBVIEW2_DOWNLOAD_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"


def _webview2_runtime_installed() -> bool:
    if os.name != "nt":
        return True

    import winreg

    runtime_key = (
        r"SOFTWARE\Microsoft\EdgeUpdate\Clients"
        r"\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    )
    for root, access in (
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
        (winreg.HKEY_CURRENT_USER, 0),
    ):
        try:
            with winreg.OpenKey(root, runtime_key, 0, winreg.KEY_READ | access) as key:
                installed_version, _ = winreg.QueryValueEx(key, "pv")
            if installed_version and installed_version != "0.0.0.0":
                return True
        except (FileNotFoundError, OSError):
            continue
    return False


def _bundle_root() -> Path:
    return Path(getattr(sys, "_MEIPASS", REPOSITORY_ROOT))


class SingleInstanceLock:
    def __init__(self) -> None:
        self._handle = None
        self._file = None

    def acquire(self) -> bool:
        if os.name == "nt":
            self._handle = ctypes.windll.kernel32.CreateMutexW(
                None, True, "Local\\ApplyPilot"
            )
            return self._handle is not None and ctypes.windll.kernel32.GetLastError() != 183

        import fcntl

        lock_path = settings.app_data_dir / "applypilot.lock"
        self._file = lock_path.open("w")
        try:
            fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            self._file.close()
            self._file = None
            return False

    def release(self) -> None:
        if self._handle is not None:
            ctypes.windll.kernel32.ReleaseMutex(self._handle)
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None
        if self._file is not None:
            import fcntl

            fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
            self._file.close()
            self._file = None


def _available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def _frontend_url(api_base: str, api_token: str) -> str:
    query = urlencode({"apiBase": api_base, "token": api_token})
    development_url = os.getenv("APPLYPILOT_FRONTEND_URL")
    if development_url:
        separator = "&" if "?" in development_url else "?"
        return f"{development_url}{separator}{query}"

    index_file = _frontend_dist_dir() / "index.html"
    if not index_file.is_file():
        raise FileNotFoundError(
            "Frontend build not found. Run 'npm run build' in frontend/ first."
        )
    return f"{api_base}/?{query}"


def _frontend_dist_dir() -> Path:
    return _bundle_root() / "frontend" / "dist"


def main() -> int:
    if not _webview2_runtime_installed():
        ctypes.windll.user32.MessageBoxW(
            None,
            "ApplyPilot requires the Microsoft Edge WebView2 Runtime. "
            "Install it from the Microsoft download page, then start ApplyPilot again.",
            "WebView2 Runtime required",
            0x40,
        )
        webbrowser.open(WEBVIEW2_DOWNLOAD_URL)
        return 1

    lock = SingleInstanceLock()
    if not lock.acquire():
        print("ApplyPilot is already running.")
        return 0

    server = None
    server_thread = None
    try:
        import webview

        port = _available_port()
        api_base = f"http://127.0.0.1:{port}"
        api_token = os.urandom(32).hex()
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(
                    api_token=api_token,
                    frontend_dist=_frontend_dist_dir(),
                ),
                host="127.0.0.1",
                port=port,
                log_level="warning",
                access_log=False,
            )
        )
        server_thread = threading.Thread(
            target=server.run, name="applypilot-api", daemon=True
        )
        server_thread.start()

        deadline = time.monotonic() + 15
        while not server.started and server_thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("The local API server failed to start.")

        webview.create_window(
            "ApplyPilot",
            _frontend_url(api_base, api_token),
            width=1440,
            height=920,
            min_size=(960, 640),
        )
        webview.start(debug=os.getenv("APPLYPILOT_DEBUG") == "1")
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        if server is not None:
            server.should_exit = True
        if server_thread is not None:
            server_thread.join(timeout=5)
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
