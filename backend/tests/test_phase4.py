import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import PendingAction
from backend.app.services.login_check import (
    LoginRequiredError,
    get_platform,
    login_check,
    require_login,
)
from desktop.browser_profile import PersistentBrowserProfile


class BrowserStub:
    def __init__(self, status="connected"):
        self.status = status
        self.opened = []
        self.checked = []

    def open_login(self, platform):
        self.opened.append(platform.id)
        return {"platform": platform.id, "channel": "chrome"}

    def check_login(self, platform):
        self.checked.append(platform.id)
        return self.status

    def close(self):
        pass


@pytest.fixture()
def client(tmp_path):
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    browser = BrowserStub()
    app = create_app(
        api_token="test-token",
        db_engine=test_engine,
        storage_dir=tmp_path,
        browser_profile=browser,
    )
    with TestClient(app) as test_client:
        yield test_client, browser
    Base.metadata.drop_all(test_engine)
    test_engine.dispose()


def test_account_api_lists_supported_sites_and_opens_manual_login(client):
    api, browser = client
    headers = {"X-ApplyPilot-Token": "test-token"}

    assert api.get("/accounts").status_code == 401
    accounts = api.get("/accounts", headers=headers)
    assert accounts.status_code == 200
    assert {item["platform"] for item in accounts.json()} == {
        "linkedin",
        "indeed",
        "glassdoor",
        "reed",
        "topjobs_lk",
    }
    opened = api.post("/accounts/linkedin/login", headers=headers)
    assert opened.status_code == 200
    assert opened.json()["status"] == "login_opened"
    assert "never collects or stores your password" in opened.json()["message"]
    assert browser.opened == ["linkedin"]
    assert api.post("/accounts/unknown/login", headers=headers).status_code == 404


def test_login_check_saves_status_and_creates_one_login_action(client):
    api, browser = client
    headers = {"X-ApplyPilot-Token": "test-token"}
    browser.status = "login_required"

    checked = api.post("/accounts/indeed/check", headers=headers)
    assert checked.status_code == 200
    assert checked.json()["status"] == "login_required"
    assert checked.json()["checked_at"]
    assert "manual" in checked.json()["message"]
    assert api.post("/accounts/indeed/check", headers=headers).status_code == 200
    assert len(api.get("/pending-actions", headers=headers).json()) == 1
    accounts = api.get("/accounts", headers=headers).json()
    indeed = next(item for item in accounts if item["platform"] == "indeed")
    assert indeed["status"] == "login_required"
    assert browser.checked == ["indeed", "indeed"]


def test_verification_check_creates_a_verification_action(client):
    api, browser = client
    headers = {"X-ApplyPilot-Token": "test-token"}
    browser.status = "verification_required"

    checked = api.post("/accounts/linkedin/check", headers=headers)
    assert checked.status_code == 200
    action = api.get("/pending-actions", headers=headers).json()[0]
    assert action["action_type"] == "verification_required"
    assert "verification manually" in action["message"]


class FakeLocator:
    def __init__(self, visible):
        self.visible = visible
        self.first = self

    def count(self):
        return int(self.visible)

    def is_visible(self):
        return self.visible


class FakePage:
    def __init__(self, visible_selectors=(), url="https://example.com/"):
        self.visible_selectors = set(visible_selectors)
        self.url = url

    def locator(self, selector):
        return FakeLocator(selector in self.visible_selectors)


@pytest.mark.parametrize(
    ("selectors", "url", "expected"),
    [
        ((".global-nav__me",), "https://www.linkedin.com/feed/", "connected"),
        (("button[aria-label*='Me']",), "https://www.linkedin.com/feed/", "connected"),
        (("#username",), "https://www.linkedin.com/login", "login_required"),
        (("[data-sitekey]",), "https://www.linkedin.com/checkpoint", "verification_required"),
        ((), "https://www.linkedin.com/feed/", "unknown"),
    ],
)
def test_login_check_is_read_only_and_classifies_site_state(selectors, url, expected):
    assert login_check("linkedin", FakePage(selectors, url)) == expected


def test_login_required_hook_is_idempotent_and_blocks_unconnected_work():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            with pytest.raises(LoginRequiredError, match="Indeed"):
                require_login(db, "indeed", "login_required", application_id=None)
            db.commit()
            with pytest.raises(LoginRequiredError):
                require_login(db, "indeed", "login_required")
            db.commit()
            actions = list(db.scalars(select(PendingAction)))
            assert len(actions) == 1
            assert actions[0].action_type == "login_required"
            assert actions[0].details == {"platform": "indeed"}
            require_login(db, "indeed", "connected")
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_persistent_profile_falls_back_to_edge_and_disables_password_saving(tmp_path):
    calls = []
    context = object()

    class Chromium:
        def launch_persistent_context(self, **options):
            calls.append(options)
            if options["channel"] == "chrome":
                raise RuntimeError("Chrome unavailable")
            return context

    class Playwright:
        chromium = Chromium()

        def stop(self):
            pass

    profile = PersistentBrowserProfile(tmp_path / "browser-profile")
    profile._start_playwright = lambda: Playwright()
    assert profile._launch_context() is context
    assert [call["channel"] for call in calls] == ["chrome", "msedge"]
    assert all(call["headless"] is False for call in calls)
    assert profile._channel == "msedge"
    preferences = json.loads(
        (tmp_path / "browser-profile" / "Default" / "Preferences").read_text()
    )
    assert preferences["credentials_enable_service"] is False
    assert preferences["profile"]["password_manager_enabled"] is False
    profile._context = None
    profile._playwright = None
    profile._closed = True
    profile._executor.shutdown(wait=True)


def test_login_and_search_reuse_the_same_persistent_context(tmp_path):
    launches = []

    class Page:
        def __init__(self):
            self.visited = []

        def is_closed(self):
            return False

        def goto(self, url, **_kwargs):
            self.visited.append(url)

    class Context:
        def __init__(self):
            self.pages = []

        def new_page(self):
            page = Page()
            self.pages.append(page)
            return page

        def close(self):
            pass

    context = Context()

    class Chromium:
        def launch_persistent_context(self, **_options):
            launches.append(True)
            return context

    class Playwright:
        chromium = Chromium()

        def stop(self):
            pass

    class Searcher:
        def search(self, browser_context, *_args, **_kwargs):
            return browser_context

    profile = PersistentBrowserProfile(tmp_path / "browser-profile")
    profile._start_playwright = lambda: Playwright()

    profile.open_login(get_platform("linkedin"))
    result = profile.run_search(Searcher(), {}, lambda: True, page_limit=1)

    assert result is context
    assert len(launches) == 1
    assert context.pages[0].visited
    profile.close()
