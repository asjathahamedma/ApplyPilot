from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from typing import Any, Callable

from backend.app.services.login_check import AccountPlatform, login_check


class PersistentBrowserProfile:
    """Owns one visible, persistent Playwright context on a dedicated thread."""

    def __init__(self, profile_dir: Path):
        self.profile_dir = profile_dir
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="applypilot-browser")
        self._playwright: Any = None
        self._context: Any = None
        self._channel: str | None = None
        self._pages: dict[str, Any] = {}
        self._application_pages: dict[int, Any] = {}
        self._closed = False

    def _start_playwright(self) -> Any:
        from playwright.sync_api import sync_playwright

        return sync_playwright().start()

    def _launch_context(self) -> Any:
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._disable_password_manager()
        self._playwright = self._start_playwright()
        failures = []
        for channel in ("chrome", "msedge"):
            try:
                context = self._playwright.chromium.launch_persistent_context(
                    user_data_dir=str(self.profile_dir),
                    channel=channel,
                    headless=False,
                    args=[
                        "--disable-save-password-bubble",
                        "--disable-features=PasswordManagerOnboarding,PasswordManagerEnableAccountStorage",
                    ],
                )
                self._channel = channel
                return context
            except Exception as error:
                failures.append(f"{channel}: {error}")
        self._playwright.stop()
        self._playwright = None
        raise RuntimeError(
            "Could not launch Chrome or Edge for account sign-in. "
            + " | ".join(failures)
        )

    def _disable_password_manager(self) -> None:
        preferences_path = self.profile_dir / "Default" / "Preferences"
        preferences_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            preferences = json.loads(preferences_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            preferences = {}
        preferences["credentials_enable_service"] = False
        preferences.setdefault("profile", {})["password_manager_enabled"] = False
        preferences_path.write_text(json.dumps(preferences), encoding="utf-8")

    def _get_context(self) -> Any:
        if self._closed:
            raise RuntimeError("The ApplyPilot browser profile has been closed.")
        if self._context is None:
            self._context = self._launch_context()
        return self._context

    def _run(self, callback: Callable[[], Any]) -> Any:
        if self._closed:
            raise RuntimeError("The ApplyPilot browser profile has been closed.")
        return self._executor.submit(callback).result()

    def _get_page(self, platform: AccountPlatform) -> Any:
        page = self._pages.get(platform.id)
        if page is None or page.is_closed():
            page = self._get_context().new_page()
            self._pages[platform.id] = page
        return page

    def open_login(self, platform: AccountPlatform) -> dict[str, str]:
        def open_page() -> dict[str, str]:
            page = self._get_page(platform)
            page.goto(platform.login_url, wait_until="domcontentloaded", timeout=30_000)
            return {"platform": platform.id, "channel": self._channel or "unknown"}

        return self._run(open_page)

    def check_login(self, platform: AccountPlatform) -> str:
        def check_page() -> str:
            page = self._get_page(platform)
            page.goto(platform.check_url, wait_until="domcontentloaded", timeout=30_000)
            page.wait_for_timeout(1500)
            return login_check(platform.id, page)

        return self._run(check_page)

    def run_search(
        self,
        searcher: Any,
        config: dict[str, Any],
        may_continue: Callable[[], bool],
        page_limit: int,
    ) -> Any:
        return self._run(
            lambda: searcher.search(
                self._get_context(), config, may_continue, page_limit=page_limit
            )
        )

    def run_application_form(
        self,
        application_id: int,
        callback: Callable[[Any], Any],
        url: str | None = None,
    ) -> Any:
        def run() -> Any:
            page = self._application_pages.get(application_id)
            if page is None or page.is_closed():
                page = self._get_context().new_page()
                self._application_pages[application_id] = page
            if url:
                page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            return callback(page)

        return self._run(run)

    def close(self) -> None:
        if self._closed:
            return

        def close_browser() -> None:
            if self._context is not None:
                self._context.close()
                self._context = None
            if self._playwright is not None:
                self._playwright.stop()
                self._playwright = None

        try:
            self._executor.submit(close_browser).result()
        finally:
            self._closed = True
            self._executor.shutdown(wait=True)
