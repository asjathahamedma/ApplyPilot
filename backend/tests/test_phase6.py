import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend.app.db.base import Base
from backend.app.main import create_app
from backend.app.models import Job, RunLog, SearchRun
from backend.app.platforms.searchers import GenericBoardSearcher, JobCandidate, SEARCHERS
from backend.app.services.search_orchestrator import SearchOrchestrator
from backend.app.services.search_scoring import JobScorer, dedupe_key


class CandidateSearcher:
    platform = "generic"

    def __init__(self, candidates):
        self.candidates = candidates

    def build_search_url(self, config):
        return str((config.get("filters") or {}).get("board_url") or "https://example.com/jobs")

    def search(self, _context, _config, may_continue, page_limit=1000):
        return [candidate for candidate in self.candidates if may_continue()]


class BrowserStub:
    def __init__(self, block=False):
        self.block = block

    def run_search(self, searcher, config, may_continue, page_limit):
        if self.block:
            while may_continue():
                time.sleep(0.01)
            return []
        return searcher.search(None, config, may_continue, page_limit)

    def close(self):
        pass


def _candidate(title, company, location, url, description, source="generic"):
    return JobCandidate(
        source=source,
        title=title,
        company=company,
        location=location,
        job_url=url,
        description=description,
    )


def test_search_orchestrator_deduplicates_scores_and_queues_by_threshold():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    candidates = [
        _candidate(
            "Senior Python Developer",
            "North-Star Ltd.",
            "London",
            "https://jobs.example/good",
            "Python developer building data systems and software services.",
        ),
        _candidate(
            "Senior, Python Developer",
            "NORTH STAR LTD",
            "london",
            "https://other.example/duplicate",
            "Python developer building data systems.",
            source="linkedin",
        ),
        _candidate(
            "Marketing Intern",
            "Another Company",
            "London",
            "https://jobs.example/intern",
            "Marketing support internship.",
        ),
        _candidate(
            "Python Analyst",
            "Analyst Co",
            "London",
            "",
            "Python analyst role with reporting and data responsibilities.",
        ),
        _candidate(
            "Data Engineer",
            "",
            "Remote",
            "https://jobs.example/data",
            "Data engineer role with Python and cloud infrastructure.",
        ),
    ]
    with Session(engine, expire_on_commit=False) as db:
        run = SearchRun(
            platforms=["generic"],
            settings={
                "config": {
                    "platform": "generic",
                    "keywords": ["python"],
                    "job_titles": ["Python Developer"],
                    "locations": ["London"],
                    "filters": {
                        "board_url": "https://example.com/jobs",
                        "minimum_score": 75,
                        "exclude_keywords": ["intern"],
                    },
                },
                "minimum_score": None,
                "max_pages": 1000,
            },
        )
        db.add(run)
        db.commit()
        run_id = run.id

    orchestrator = SearchOrchestrator(
        lambda: Session(engine, expire_on_commit=False),
        BrowserStub(),
        {"generic": CandidateSearcher(candidates)},
        JobScorer(),
    )
    orchestrator.run(run_id)

    with Session(engine) as db:
        jobs = list(db.scalars(select(Job).order_by(Job.id)))
        run = db.get(SearchRun, run_id)
        assert run.status == "completed"
        assert (run.found_count, run.queued_count, run.skipped_count, run.duplicate_count) == (
            4,
            1,
            1,
            1,
        )
        assert [job.status for job in jobs] == ["queued", "skipped", "manual", "manual"]
        assert jobs[0].match_score >= 75
        assert jobs[0].details["score_reasons"]
        assert jobs[1].match_score == 0
        assert jobs[2].job_url == ""
        assert jobs[3].company == ""
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_search_failure_is_saved_to_run_and_application_logs():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        run = SearchRun(
            platforms=["generic"],
            settings={
                "config": {
                    "platform": "generic",
                    "keywords": ["engineer"],
                    "filters": {"board_url": "https://jobs.example.test/search"},
                }
            },
        )
        db.add(run)
        db.commit()
        run_id = run.id

    class BrokenBrowser:
        def run_search(self, *_args, **_kwargs):
            raise RuntimeError("Browser navigation failed")

    SearchOrchestrator(
        lambda: Session(engine, expire_on_commit=False),
        BrokenBrowser(),
        {"generic": CandidateSearcher([])},
        JobScorer(),
    ).run(run_id)

    with Session(engine) as db:
        run = db.get(SearchRun, run_id)
        log = db.scalar(select(RunLog).where(RunLog.category == "search"))
        assert run.status == "failed"
        assert run.error == "Browser navigation failed"
        assert log.details == {
            "search_run_id": run_id,
            "error": "Browser navigation failed",
        }
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_normalized_dedupe_handles_case_accents_and_punctuation():
    assert dedupe_key("Déveloper, Python", "North-Star Ltd.", "São Paulo") == dedupe_key(
        "developer python", "NORTH STAR LTD", "Sao-Paulo"
    )


@pytest.mark.parametrize(
    ("platform", "keyword_parameter", "location_parameter"),
    [
        ("linkedin", "keywords", "location"),
        ("indeed", "q", "l"),
        ("glassdoor", "sc.keyword", "locKeyword"),
        ("reed", "keywords", "location"),
        ("topjobs_lk", "q", "l"),
    ],
)
def test_platform_searchers_build_keyword_and_location_queries(
    platform, keyword_parameter, location_parameter
):
    url = SEARCHERS[platform].build_search_url(
        {"keywords": ["python", "data"], "locations": ["Remote"], "filters": {}}
    )
    query = parse_qs(urlsplit(url).query)
    assert query[keyword_parameter] == ["python data"]
    assert query[location_parameter] == ["Remote"]


class FakeLocator:
    def __init__(self, text="", attributes=None, visible=True):
        self.text = text
        self.attributes = attributes or {}
        self.visible = visible
        self.first = self

    def count(self):
        return int(bool(self.text or self.attributes))

    def inner_text(self, timeout=None):
        return self.text

    def get_attribute(self, name, timeout=None):
        return self.attributes.get(name)

    def is_visible(self):
        return self.visible

    def wait_for(self, state=None, timeout=None):
        return None

    def click(self, timeout=None):
        return None


class FakeCard:
    def __init__(self, title, href):
        self.values = {
            "job-title": title,
            "company": "Example Co",
            "location": "Remote",
            "a[href]": href,
            "description": "A short summary.",
        }

    def locator(self, selector):
        match = next((value for key, value in self.values.items() if key in selector), "")
        attributes = {"href": match} if "a[href]" in selector and match else {}
        return FakeLocator(text="" if attributes else match, attributes=attributes)

    def get_attribute(self, name, timeout=None):
        return None


class FakeCards:
    def __init__(self, cards):
        self.cards = cards
        self.first = self

    def wait_for(self, state=None, timeout=None):
        return None

    def count(self):
        return len(self.cards)

    def nth(self, index):
        return self.cards[index]


class FakeSearchPage:
    def __init__(self, detail=False):
        self.detail = detail
        self.page_number = 1
        self.url = "about:blank"

    def goto(self, url, **_kwargs):
        self.url = url
        if "page=2" in url:
            self.page_number = 2

    def locator(self, selector):
        if self.detail:
            if "description" in selector:
                return FakeLocator(text="Full job description. " * 12)
            return FakeLocator()
        if "data-job-id" in selector:
            title = "Python Developer" if self.page_number == 1 else "Data Engineer"
            return FakeCards([FakeCard(title, f"https://board.example/job/{self.page_number}")])
        if "rel='next'" in selector and self.page_number == 1:
            return FakeLocator(attributes={"href": "https://board.example/jobs?page=2"})
        return FakeLocator(visible=False)

    def close(self):
        pass


class FakeSearchContext:
    def __init__(self):
        self.pages = []

    def new_page(self):
        page = FakeSearchPage(detail=bool(self.pages))
        self.pages.append(page)
        return page


def test_generic_searcher_paginates_and_extracts_full_descriptions():
    searcher = GenericBoardSearcher()
    results = searcher.search(
        FakeSearchContext(),
        {
            "keywords": ["python"],
            "locations": ["Remote"],
            "filters": {"board_url": "https://board.example/jobs"},
        },
        lambda: True,
        page_limit=10,
    )
    assert [item.title for item in results] == ["Python Developer", "Data Engineer"]
    assert all(item.description.startswith("Full job description") for item in results)


@pytest.fixture()
def search_client(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'search.sqlite'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    app = create_app(
        api_token="test-token",
        db_engine=engine,
        storage_dir=tmp_path,
        browser_profile=BrowserStub(block=True),
        searchers=SEARCHERS,
    )
    with TestClient(app) as client:
        yield client
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_search_run_controls_dashboard_and_job_filters(search_client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}
    assert search_client.get("/dashboard").status_code == 401
    config = search_client.post(
        "/search-configs",
        headers=headers,
        json={
            "name": "Python roles",
            "enabled": True,
            "platform": "generic",
            "keywords": ["python"],
            "locations": ["Remote"],
            "job_titles": ["Python developer"],
            "filters": {"board_url": "https://example.com/jobs"},
        },
    )
    assert config.status_code == 201
    started = search_client.post(
        "/search-runs",
        headers=headers,
        json={"search_config_id": config.json()["id"]},
    )
    assert started.status_code == 202
    run_id = started.json()["id"]

    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        current = search_client.get(f"/search-runs/{run_id}", headers=headers).json()
        if current["status"] == "running":
            break
        time.sleep(0.01)
    assert current["status"] == "running"
    paused = search_client.post(f"/search-runs/{run_id}/pause", headers=headers)
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"
    resumed = search_client.post(f"/search-runs/{run_id}/resume", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["control"] == "run"
    stopped = search_client.post(f"/search-runs/{run_id}/stop", headers=headers)
    assert stopped.status_code == 200

    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        current = search_client.get(f"/search-runs/{run_id}", headers=headers).json()
        if current["status"] == "stopped":
            break
        time.sleep(0.01)
    assert current["status"] == "stopped"
    assert search_client.get("/search-runs", headers=headers).json()[0]["id"] == run_id
    dashboard = search_client.get("/dashboard", headers=headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["active_search_runs"] == 0
    assert search_client.get("/jobs?status=queued", headers=headers).json() == []
    assert search_client.get("/search-runs/999", headers=headers).status_code == 404
    assert search_client.post("/search-runs/999/stop", headers=headers).status_code == 404


def test_generic_board_requires_explicit_board_url(search_client: TestClient):
    headers = {"X-ApplyPilot-Token": "test-token"}
    response = search_client.post(
        "/search-runs",
        headers=headers,
        json={
            "config": {
                "platform": "generic",
                "filters": {},
            }
        },
    )
    assert response.status_code == 422
