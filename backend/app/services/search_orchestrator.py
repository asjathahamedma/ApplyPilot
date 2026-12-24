from __future__ import annotations

import json
import time
from threading import Event
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import Job, PendingAction, Profile, RunLog, SearchConfig, SearchRun
from backend.app.platforms.searchers import (
    BoardSearcher,
    JobCandidate,
    SearchVerificationRequiredError,
)
from backend.app.services.search_scoring import JobScorer, dedupe_key
from backend.app.services.pending_actions import create_pending_action


def _bounded_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        return max(minimum, min(maximum, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


class SearchOrchestrator:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        browser: Any,
        searchers: dict[str, BoardSearcher],
        scorer: JobScorer | None = None,
        stop_event: Event | None = None,
    ):
        self.session_factory = session_factory
        self.browser = browser
        self.searchers = searchers
        self.scorer = scorer or JobScorer()
        self.stop_event = stop_event

    def _control(self, run_id: int) -> str:
        if self.stop_event is not None and self.stop_event.is_set():
            return "stop"
        with self.session_factory() as db:
            run = db.get(SearchRun, run_id)
            return run.control if run else "stop"

    def _may_continue(self, run_id: int) -> bool:
        while True:
            control = self._control(run_id)
            if control == "stop":
                return False
            if control != "pause":
                with self.session_factory() as db:
                    run = db.get(SearchRun, run_id)
                    if run and run.status == "paused":
                        run.status = "running"
                        db.commit()
                return True
            with self.session_factory() as db:
                run = db.get(SearchRun, run_id)
                if run and run.status != "paused":
                    run.status = "paused"
                    db.commit()
            time.sleep(0.2)

    def run(self, run_id: int) -> None:
        try:
            with self.session_factory() as db:
                run = db.get(SearchRun, run_id)
                if run is None:
                    return
                run.status = "running"
                run.started_at = datetime.now(timezone.utc)
                run.error = ""
                if run.search_config_id:
                    search_config = db.get(SearchConfig, run.search_config_id)
                    config = self._config_dict(search_config) if search_config else {}
                else:
                    config = dict(run.settings.get("config") or {})
                options = dict(run.settings or {})
                run_platforms = list(run.platforms or [])
                profile = db.scalar(select(Profile).order_by(Profile.id).limit(1))
                profile_data = (
                    {
                        "headline": profile.headline,
                        "summary": profile.summary,
                        "years_experience": profile.years_experience,
                    }
                    if profile
                    else {}
                )
                db.commit()

            local_config = {**config, "filters": dict(config.get("filters") or {})}
            if options.get("minimum_score") is not None:
                local_config["filters"]["minimum_score"] = options["minimum_score"]
            page_limit = _bounded_int(
                options.get("max_pages")
                or local_config["filters"].get("max_pages")
                or 1000,
                default=1000,
                minimum=1,
                maximum=1000,
            )
            seen = self._existing_dedupe_keys()
            for platform in run_platforms:
                if platform not in self.searchers:
                    raise ValueError(f"Unsupported search platform: {platform}")
                if not self._may_continue(run_id):
                    break
                search_config = {
                    **local_config,
                    "platform": platform,
                    "filters": local_config["filters"],
                }
                searcher = self.searchers[platform]
                candidates = self.browser.run_search(
                    searcher,
                    search_config,
                    lambda: self._may_continue(run_id),
                    page_limit,
                )
                for candidate in candidates:
                    if not self._may_continue(run_id):
                        break
                    key = dedupe_key(candidate.title, candidate.company, candidate.location)
                    if not key[0] or key in seen:
                        if key[0] and key in seen:
                            self._increment(run_id, "duplicate_count")
                        continue
                    seen.add(key)
                    self._save_candidate(
                        run_id, candidate, search_config, profile_data, key
                    )

            with self.session_factory() as db:
                run = db.get(SearchRun, run_id)
                if run:
                    run.status = "stopped" if run.control == "stop" else "completed"
                    run.finished_at = datetime.now(timezone.utc)
                    db.commit()
        except SearchVerificationRequiredError as exc:
            with self.session_factory() as db:
                run = db.get(SearchRun, run_id)
                if run:
                    run.status = "paused"
                    run.control = "pause"
                    run.error = str(exc)[:2000]
                    existing = db.scalar(
                        select(PendingAction.id)
                        .where(
                            PendingAction.status == "pending",
                            PendingAction.action_type == "verification_required",
                            PendingAction.details["search_run_id"].as_integer() == run_id,
                        )
                        .limit(1)
                    )
                    if existing is None:
                        create_pending_action(
                            db,
                            action_type="verification_required",
                            title=f"Complete verification for {exc.platform}",
                            message=(
                                "A verification challenge interrupted job search. Complete it "
                                "manually in the browser, then resume the search run."
                            ),
                            details={"platform": exc.platform, "search_run_id": run_id},
                        )
                    db.commit()
        except Exception as exc:
            with self.session_factory() as db:
                run = db.get(SearchRun, run_id)
                if run:
                    error_message = str(exc)[:2000]
                    run.status = "failed"
                    run.error = error_message
                    run.finished_at = datetime.now(timezone.utc)
                    db.add(
                        RunLog(
                            level="error",
                            category="search",
                            message="Job search run failed",
                            details={"search_run_id": run_id, "error": error_message},
                        )
                    )
                    db.commit()

    @staticmethod
    def _config_dict(config: SearchConfig | None) -> dict[str, Any]:
        if config is None:
            return {}
        return {
            "name": config.name,
            "platform": config.platform,
            "keywords": config.keywords or [],
            "locations": config.locations or [],
            "job_titles": config.job_titles or [],
            "filters": config.filters or {},
        }

    def _existing_dedupe_keys(self) -> set[tuple[str, str, str]]:
        with self.session_factory() as db:
            return {
                dedupe_key(job.title, job.company, job.location)
                for job in db.scalars(select(Job))
                if job.title
            }

    def _increment(self, run_id: int, counter: str) -> None:
        with self.session_factory() as db:
            run = db.get(SearchRun, run_id)
            if run:
                setattr(run, counter, getattr(run, counter) + 1)
                db.commit()

    def _save_candidate(
        self,
        run_id: int,
        candidate: JobCandidate,
        config: dict[str, Any],
        profile: dict[str, Any],
        key: tuple[str, str, str],
    ) -> None:
        result = self.scorer.score(candidate, config, profile)
        threshold = _bounded_int(
            (config.get("filters") or {}).get("minimum_score", 70),
            default=70,
            minimum=0,
            maximum=100,
        )
        status = "scored"
        if not candidate.company or not candidate.job_url:
            status = "manual"
        elif result["hard_rejected"] or result["score"] < threshold:
            status = "skipped"
        else:
            status = "queued"

        details = {
            "search_run_id": run_id,
            "dedupe_key": list(key),
            "score_reasons": result["reasons"],
            "hard_score": result["hard_score"],
            "ai_score": result["ai_score"],
            "threshold": threshold,
        }
        normalized_key = json.dumps(key, ensure_ascii=True, separators=(",", ":"))
        with self.session_factory() as db:
            duplicate = db.scalar(
                select(Job.id).where(
                    (Job.dedupe_key == normalized_key)
                    | (
                        (Job.source == candidate.source)
                        & (Job.external_id == candidate.external_id)
                        & (candidate.external_id is not None)
                    )
                ).limit(1)
            )
            if duplicate is not None:
                run = db.get(SearchRun, run_id)
                if run:
                    run.duplicate_count += 1
                    db.commit()
                return
            job = Job(
                external_id=candidate.external_id,
                dedupe_key=normalized_key,
                source=candidate.source,
                title=candidate.title[:300],
                company=candidate.company[:300],
                location=candidate.location[:300],
                job_url=candidate.job_url[:1500],
                description=candidate.description,
                status="found",
                details=details,
            )
            db.add(job)
            run = db.get(SearchRun, run_id)
            if run:
                run.found_count += 1
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                duplicate_run = db.get(SearchRun, run_id)
                if duplicate_run:
                    duplicate_run.duplicate_count += 1
                    db.commit()
                return

            job_id = job.id
            job = db.get(Job, job_id)
            job.match_score = result["score"]
            job.status = "scored"
            db.commit()
            job.status = status
            run = db.get(SearchRun, run_id)
            if run:
                if status == "queued":
                    run.queued_count += 1
                elif status == "skipped":
                    run.skipped_count += 1
            db.commit()
