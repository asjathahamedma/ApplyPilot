from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Any, Callable
from urllib.parse import parse_qsl, quote_plus, urlencode, urljoin, urlsplit, urlunsplit


class SearchConfigurationError(ValueError):
    pass


class SearchVerificationRequiredError(RuntimeError):
    def __init__(self, platform: str):
        self.platform = platform
        super().__init__(f"Complete the {platform} verification manually before searching.")


@dataclass(frozen=True)
class JobCandidate:
    source: str
    title: str
    company: str
    location: str
    job_url: str
    description: str = ""
    external_id: str | None = None


class BoardSearcher:
    platform: str
    search_url: str
    selectors_module: str
    keyword_parameter = "q"
    location_parameter = "l"

    def __init__(self) -> None:
        self.selectors = import_module(self.selectors_module).SELECTORS

    def build_search_url(self, config: dict[str, Any]) -> str:
        keywords = " ".join(config.get("keywords") or config.get("job_titles") or [])
        location = ", ".join(config.get("locations") or [])
        filters = config.get("filters") or {}
        if self.platform == "generic":
            base_url = str(filters.get("board_url") or "").strip()
            if not base_url:
                raise SearchConfigurationError(
                    "Set filters.board_url to the job board search URL before starting a generic search."
                )
            parts = urlsplit(base_url)
            if parts.scheme not in {"http", "https"} or not parts.netloc:
                raise SearchConfigurationError("Generic board URLs must use HTTP or HTTPS.")
            query = dict(parse_qsl(parts.query, keep_blank_values=True))
            if "{keywords}" in base_url or "{location}" in base_url:
                return (
                    base_url.replace("{keywords}", quote_plus(keywords))
                    .replace("{location}", quote_plus(location))
                )
            if keywords:
                query[str(filters.get("keyword_parameter", "q"))] = keywords
            if location:
                query[str(filters.get("location_parameter", "location"))] = location
            return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
        parts = urlsplit(self.search_url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        if keywords:
            query[self.keyword_parameter] = keywords
        if location:
            query[self.location_parameter] = location
        for name in ("job_type", "date_posted"):
            if filters.get(name):
                query[str(filters.get(f"{name}_parameter", name))] = str(filters[name])
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

    @staticmethod
    def _text(locator: Any) -> str:
        try:
            return " ".join((locator.inner_text(timeout=1500) or "").split())
        except Exception:
            return ""

    @staticmethod
    def _attribute(locator: Any, name: str) -> str:
        try:
            return str(locator.get_attribute(name, timeout=1500) or "")
        except Exception:
            return ""

    def _first_text(self, card: Any, selector: str) -> str:
        for alternative in selector.split(","):
            try:
                locator = card.locator(alternative.strip()).first
                if locator.count():
                    text = self._text(locator)
                    if text:
                        return text
            except Exception:
                continue
        return ""

    def _first_link(self, card: Any, selector: str, page_url: str) -> str:
        for alternative in selector.split(","):
            try:
                locator = card.locator(alternative.strip()).first
                if locator.count():
                    href = self._attribute(locator, "href")
                    if href:
                        return urljoin(page_url, href)
            except Exception:
                continue
        return ""

    def _candidate(self, card: Any, page_url: str) -> JobCandidate | None:
        title = self._first_text(card, self.selectors["title"])
        company = self._first_text(card, self.selectors["company"])
        location = self._first_text(card, self.selectors["location"])
        job_url = self._first_link(card, self.selectors["link"], page_url)
        description = self._first_text(card, self.selectors["card_description"])
        external_id = ""
        for name in ("data-job-id", "data-jk", "data-id"):
            external_id = self._attribute(card, name)
            if external_id:
                break
        if not title:
            return None
        return JobCandidate(
            source=self.platform,
            title=title,
            company=company,
            location=location,
            job_url=job_url,
            description=description,
            external_id=external_id or None,
        )

    def _extract_description(self, detail_page: Any) -> str:
        for alternative in self.selectors["description"].split(","):
            try:
                locator = detail_page.locator(alternative.strip()).first
                if locator.count():
                    content = self._text(locator)
                    if len(content) > 80:
                        return content
            except Exception:
                continue
        return ""

    def search(
        self,
        context: Any,
        config: dict[str, Any],
        may_continue: Callable[[], bool],
        page_limit: int = 1000,
    ) -> list[JobCandidate]:
        """Read every available result page and enrich listings from detail pages."""
        page = context.new_page()
        candidates: list[JobCandidate] = []
        seen_pages: set[tuple[str, str]] = set()
        url = self.build_search_url(config)
        page_already_loaded = False
        try:
            for _ in range(max(1, page_limit)):
                if not may_continue():
                    break
                if not page_already_loaded:
                    page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                page_already_loaded = False
                if self._verification_required(page):
                    raise SearchVerificationRequiredError(self.platform)
                page_url = str(getattr(page, "url", url))
                cards = page.locator(self.selectors["cards"])
                try:
                    cards.first.wait_for(state="visible", timeout=8_000)
                except Exception:
                    pass
                try:
                    count = cards.count()
                except Exception:
                    count = 0
                if not count:
                    break
                page_candidates: list[JobCandidate] = []
                for index in range(count):
                    if not may_continue():
                        break
                    candidate = self._candidate(cards.nth(index), page_url)
                    if candidate is not None:
                        page_candidates.append(candidate)
                fingerprint = "|".join(
                    f"{candidate.title}:{candidate.job_url}"
                    for candidate in page_candidates
                )
                marker = (page_url, fingerprint)
                if marker in seen_pages:
                    break
                seen_pages.add(marker)
                candidates.extend(page_candidates)
                if not may_continue():
                    break
                next_url, clicked = self._next_page(page, page_url)
                if not next_url:
                    break
                url = next_url
                page_already_loaded = clicked

            detail_page = context.new_page()
            try:
                enriched: list[JobCandidate] = []
                for candidate in candidates:
                    if not may_continue() or not candidate.job_url:
                        enriched.append(candidate)
                        continue
                    try:
                        detail_page.goto(
                            candidate.job_url, wait_until="domcontentloaded", timeout=30_000
                        )
                        description = self._extract_description(detail_page)
                    except Exception:
                        description = ""
                    if len(description) > len(candidate.description):
                        candidate = JobCandidate(
                            source=candidate.source,
                            title=candidate.title,
                            company=candidate.company,
                            location=candidate.location,
                            job_url=candidate.job_url,
                            description=description,
                            external_id=candidate.external_id,
                        )
                    enriched.append(candidate)
                return enriched
            finally:
                detail_page.close()
        finally:
            page.close()

    def _next_page(self, page: Any, page_url: str) -> tuple[str, bool]:
        for alternative in self.selectors["next"].split(","):
            try:
                locator = page.locator(alternative.strip()).first
                if locator.count() and locator.is_visible():
                    href = self._attribute(locator, "href")
                    if href:
                        return urljoin(page_url, href), False
                    locator.click(timeout=1500)
                    try:
                        page.wait_for_load_state("domcontentloaded", timeout=5_000)
                    except Exception:
                        pass
                    return str(getattr(page, "url", page_url)), True
            except Exception:
                continue
        return "", False

    def _verification_required(self, page: Any) -> bool:
        selectors = [
            "iframe[src*='captcha']",
            "iframe[title*='captcha' i]",
            "[id*='captcha' i]",
            "[class*='captcha' i]",
            "[data-sitekey]",
            "[data-testid*='challenge' i]",
            "[class*='verification' i]",
        ]
        for key in ("captcha", "verification"):
            value = self.selectors.get(key, "")
            selectors.extend(
                item.strip()
                for item in str(value).split(",")
                if item.strip()
            )
        for selector in selectors:
            try:
                locator = page.locator(selector).first
                if locator.count() and locator.is_visible():
                    return True
            except Exception:
                continue
        current_url = str(getattr(page, "url", "")).casefold()
        return any(marker in current_url for marker in ("/captcha", "/challenge", "/checkpoint"))


class LinkedInSearcher(BoardSearcher):
    platform = "linkedin"
    search_url = "https://www.linkedin.com/jobs/search/"
    selectors_module = "backend.app.platforms.linkedin.selectors"
    keyword_parameter = "keywords"
    location_parameter = "location"


class IndeedSearcher(BoardSearcher):
    platform = "indeed"
    search_url = "https://www.indeed.com/jobs"
    selectors_module = "backend.app.platforms.indeed.selectors"


class GlassdoorSearcher(BoardSearcher):
    platform = "glassdoor"
    search_url = "https://www.glassdoor.com/Job/jobs.htm"
    selectors_module = "backend.app.platforms.glassdoor.selectors"
    keyword_parameter = "sc.keyword"
    location_parameter = "locKeyword"


class ReedSearcher(BoardSearcher):
    platform = "reed"
    search_url = "https://www.reed.co.uk/jobs"
    selectors_module = "backend.app.platforms.reed.selectors"
    keyword_parameter = "keywords"
    location_parameter = "location"


class TopJobsLKSearcher(BoardSearcher):
    platform = "topjobs_lk"
    search_url = "https://www.topjobs.lk/"
    selectors_module = "backend.app.platforms.topjobs_lk.selectors"


class GenericBoardSearcher(BoardSearcher):
    platform = "generic"
    search_url = ""
    selectors_module = "backend.app.platforms.generic.selectors"


SEARCHERS = {
    searcher.platform: searcher()
    for searcher in (
        LinkedInSearcher,
        IndeedSearcher,
        GlassdoorSearcher,
        ReedSearcher,
        TopJobsLKSearcher,
        GenericBoardSearcher,
    )
}
