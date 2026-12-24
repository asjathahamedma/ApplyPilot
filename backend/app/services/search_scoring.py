from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from backend.app.platforms.searchers import JobCandidate
from backend.app.services.ai_provider import AIProvider, AIProviderError


def normalize_job_value(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).casefold()
    value = "".join(character for character in value if not unicodedata.combining(character))
    return " ".join(re.findall(r"\w+", value, flags=re.UNICODE))


def dedupe_key(title: str, company: str, location: str) -> tuple[str, str, str]:
    return tuple(normalize_job_value(value[:300]) for value in (title, company, location))


def _terms(value: str) -> set[str]:
    return {term for term in normalize_job_value(value).split() if len(term) > 1}


class JobScorer:
    def __init__(self, ai_provider: AIProvider | None = None):
        self.ai_provider = ai_provider

    def score(
        self,
        candidate: JobCandidate,
        config: dict[str, Any],
        profile: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        profile = profile or {}
        filters = config.get("filters") or {}
        title_targets = list(config.get("job_titles") or [])
        keyword_targets = list(config.get("keywords") or [])
        target_text = " ".join(title_targets + keyword_targets)
        job_text = f"{candidate.title} {candidate.description}"
        job_terms = _terms(job_text)
        target_terms = _terms(target_text)
        title_terms = _terms(candidate.title)
        target_title_terms = _terms(" ".join(title_targets))
        profile_terms = _terms(
            f"{profile.get('headline', '')} {profile.get('summary', '')}"
        )

        excluded_values = filters.get("exclude_keywords", [])
        if isinstance(excluded_values, str):
            excluded_values = [excluded_values]
        excluded = [
            term
            for term in excluded_values
            if _terms(str(term)) & _terms(job_text)
        ]
        wanted_locations = [_terms(str(item)) for item in config.get("locations") or []]
        actual_location = _terms(candidate.location)
        location_mismatch = bool(
            wanted_locations
            and actual_location
            and not any(
                wanted & actual_location or "remote" in wanted and "remote" in actual_location
                for wanted in wanted_locations
            )
            and "remote" not in actual_location
        )

        title_score = (
            round(40 * len(title_terms & target_title_terms) / len(target_title_terms))
            if target_title_terms
            else 25
        )
        keyword_score = (
            round(25 * len(job_terms & target_terms) / len(target_terms))
            if target_terms
            else 15
        )
        profile_score = (
            round(20 * len(job_terms & profile_terms) / len(profile_terms))
            if profile_terms
            else 10
        )
        location_score = 15 if not wanted_locations or actual_location else 7
        if wanted_locations and actual_location and not location_mismatch:
            location_score = 15
        hard_score = max(0, min(100, title_score + keyword_score + profile_score + location_score))
        reasons = [
            f"Title relevance: {title_score}/40",
            f"Search-term relevance: {keyword_score}/25",
            f"Profile relevance: {profile_score}/20",
            f"Location relevance: {location_score}/15",
        ]
        if excluded:
            reasons.append(f"Excluded terms matched: {', '.join(map(str, excluded))}")
        if location_mismatch:
            reasons.append("Location does not match the configured search locations")

        ai_score = None
        if not excluded and not location_mismatch and self.ai_provider is not None:
            prompt = (
                "Score this job match from 0 to 100 based only on the candidate's stated "
                "professional profile and the job. Do not infer personal attributes. "
                "Return JSON with an integer score and a short reason.\n"
                f"Profile: {json.dumps({'headline': profile.get('headline', ''), 'summary': profile.get('summary', ''), 'years_experience': profile.get('years_experience')})}\n"
                f"Search targets: {json.dumps(title_targets + keyword_targets)}\n"
                f"Job: {json.dumps({'title': candidate.title, 'company': candidate.company, 'location': candidate.location, 'description': candidate.description[:10000]})}"
            )
            try:
                result = self.ai_provider.generate_json(prompt, max_attempts=1)
                value = result.get("score")
                if isinstance(value, (float, int)) and not isinstance(value, bool):
                    ai_score = max(0, min(100, round(value)))
                    if result.get("reason"):
                        reasons.append(f"AI: {str(result['reason'])[:500]}")
            except (AIProviderError, ValueError, TypeError, KeyError):
                ai_score = None

        score = hard_score if ai_score is None else round(hard_score * 0.6 + ai_score * 0.4)
        hard_rejected = bool(excluded or location_mismatch)
        return {
            "score": 0 if hard_rejected else max(0, min(100, score)),
            "hard_score": hard_score,
            "ai_score": ai_score,
            "hard_rejected": hard_rejected,
            "reasons": reasons,
        }
