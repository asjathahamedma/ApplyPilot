from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    Application,
    ApplicationAnswer,
    PendingAction,
    Profile,
    QABank,
    Resume,
)
from backend.app.services.ai_provider import AIProvider, AIProviderError
from backend.app.services.pending_actions import create_pending_action

_FIELD_SELECTORS = "input, select, textarea"
_SENSITIVE = re.compile(
    r"\b(ssn|social security|date of birth|birth date|dob|password|"
    r"work authorization|authorized to work|visa|sponsorship|ethnicity|race|gender|"
    r"disability|veteran|criminal|background check|citizenship|"
    r"nationality|demographic|medical|health|salary history)\b",
    re.I,
)
_PROFILE_ALIASES = {
    "full_name": ("name", "full name", "legal name", "first and last name"),
    "email": ("email", "e-mail"),
    "phone": ("phone", "telephone", "mobile", "cell phone"),
    "location": ("location", "city", "address", "where are you located"),
    "headline": ("headline", "professional title", "current title"),
    "summary": ("summary", "about you", "professional summary"),
    "linkedin_url": ("linkedin", "linkedin url", "linkedin profile"),
    "portfolio_url": ("portfolio", "website", "personal site"),
    "years_experience": ("years of experience", "experience in years"),
}


@dataclass(frozen=True)
class AnswerMatch:
    answer: str
    source: str
    confidence: float


def _normalize(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def _similarity(left: str, right: str) -> float:
    a, b = _normalize(left), _normalize(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()


def extract_form_fields(page: Any) -> list[dict[str, Any]]:
    """Read visible application controls and their associated accessible labels."""
    return page.evaluate(
        """() => {
          const controls = [...document.querySelectorAll('input, select, textarea')];
          const labelFor = el => {
            const labels = [...(el.labels || [])].map(x => x.innerText || x.textContent || '');
            const labelledBy = (el.getAttribute('aria-labelledby') || '')
              .split(/\\s+/).map(id => document.getElementById(id)?.innerText || '').join(' ');
            const fieldset = el.closest('fieldset');
            const legend = fieldset?.querySelector('legend')?.innerText || '';
            const parentLabel = el.closest('label')?.innerText || '';
            return {group: legend, label: [labels.join(' '), el.getAttribute('aria-label'), labelledBy, legend,
              parentLabel, el.getAttribute('placeholder'), el.getAttribute('name'),
              el.getAttribute('id')].filter(Boolean).join(' ').replace(/\\s+/g, ' ').trim()};
          };
          return controls.map((el, index) => {
            const type = el.tagName === 'SELECT'
              ? 'select'
              : (el.type || el.tagName).toLowerCase();
            const options = el.tagName === 'SELECT'
              ? [...el.options].filter(option => option.value !== '').map(option => ({
                  value: option.value, label: (option.label || option.textContent || '').trim()
                })) : [];
            const labelInfo = labelFor(el);
            return {index, tag: el.tagName.toLowerCase(), type, name: el.name || '',
              id: el.id || '', label: labelInfo.label, group_label: labelInfo.group,
              value: el.value || '', required: !!el.required,
              disabled: !!el.disabled, visible: !!(el.offsetWidth || el.offsetHeight ||
                el.getClientRects().length), options,
              checked: !!el.checked, accept: el.getAttribute('accept') || ''};
          }).filter(field => (field.visible || field.type === 'file') && !field.disabled &&
            !['hidden', 'submit', 'button', 'reset', 'image'].includes(field.type))
            .map(field => ['radio', 'checkbox'].includes(field.type) && field.group_label
              ? {...field, group_indices: controls.map((control, index) =>
                  control.type === field.type && control.name === field.name ? index : -1)
                  .filter(index => index >= 0)}
              : field);
        }"""
    )


def _profile_match(label: str, profile: Profile | None) -> AnswerMatch | None:
    if profile is None:
        return None
    normalized_label = _normalize(label)
    name_parts = (profile.full_name or "").split()
    if name_parts and re.search(r"\b(first|given) name\b", normalized_label):
        return AnswerMatch(name_parts[0], "profile", 1.0)
    if len(name_parts) > 1 and re.search(r"\b(last|family|surname) name\b", normalized_label):
        return AnswerMatch(name_parts[-1], "profile", 1.0)
    best: tuple[float, str] | None = None
    for key, aliases in _PROFILE_ALIASES.items():
        if key == "full_name" and re.search(
            r"\b(first|given|last|family|surname) name\b", normalized_label
        ):
            continue
        value = getattr(profile, key, None)
        if value is None or not str(value).strip():
            continue
        for alias in aliases:
            confidence = _similarity(label, alias)
            if _normalize(alias) in _normalize(label):
                confidence = max(confidence, 0.96)
            if best is None or confidence > best[0]:
                best = confidence, str(value)
    if best and best[0] >= 0.78:
        return AnswerMatch(best[1], "profile", best[0])
    return None


def _qa_match(label: str, entries: list[QABank]) -> tuple[AnswerMatch | None, QABank | None]:
    best_score, best_entry = 0.0, None
    for entry in entries:
        score = _similarity(label, entry.question)
        if _normalize(entry.question) in _normalize(label):
            score = max(score, 0.96)
        if score > best_score:
            best_score, best_entry = score, entry
    if best_entry is not None and best_score >= 0.74 and best_entry.answer.strip():
        return AnswerMatch(best_entry.answer, "qa_bank", best_score), best_entry
    return None, None


def match_answer(
    label: str,
    profile: Profile | None,
    entries: list[QABank],
    ai_provider: AIProvider | None = None,
) -> tuple[AnswerMatch | None, QABank | None]:
    profile_match = _profile_match(label, profile)
    qa_match, qa_entry = _qa_match(label, entries)
    if profile_match and profile_match.confidence >= 0.9 and (
        qa_match is None or profile_match.confidence >= qa_match.confidence
    ):
        return profile_match, None
    if qa_match and qa_match.confidence >= 0.86:
        return qa_match, qa_entry
    if ai_provider is not None and entries:
        approved_answers = [
            {"id": entry.id, "question": entry.question, "answer": entry.answer}
            for entry in entries
            if entry.answer.strip()
        ]
        prompt = (
            "Map an application question to one existing saved answer. Do not invent or "
            "rewrite facts. Return JSON {\"qa_id\": integer|null, \"confidence\": number}. "
            f"Question: {label!r}. Saved answers: {approved_answers!r}"
        )
        try:
            result = ai_provider.generate_json(prompt, max_attempts=1)
            entry_id = result.get("qa_id")
            confidence = float(result.get("confidence", 0))
            entry = next((item for item in entries if item.id == entry_id), None)
            if entry and entry.answer.strip() and confidence >= 0.8:
                return AnswerMatch(entry.answer, "ai_mapping", min(confidence, 0.99)), entry
        except (AIProviderError, TypeError, ValueError):
            pass
    best = max(
        [match for match in (profile_match, qa_match) if match is not None],
        key=lambda item: item.confidence,
        default=None,
    )
    return (best, qa_entry if best is qa_match else None)


def _match_option(answer: str, options: list[dict[str, Any]]) -> dict[str, Any] | None:
    ranked = sorted(
        ((_similarity(answer, str(option.get("label", ""))), option) for option in options),
        key=lambda item: item[0],
        reverse=True,
    )
    if not ranked:
        return None
    score, option = ranked[0]
    if _normalize(answer) in {"yes", "true"} and _normalize(str(option["label"])) in {"yes", "i agree"}:
        score = 1
    if _normalize(answer) in {"no", "false"} and _normalize(str(option["label"])) == "no":
        score = 1
    return option if score >= 0.78 else None


def _is_resume_field(field: dict[str, Any], label: str) -> bool:
    text = " ".join((label, str(field.get("name", "")), str(field.get("id", ""))))
    return bool(re.search(r"\b(resume|cv|curriculum vitae)\b", text, re.I))


def _screenshot(page: Any, screenshot_dir: Path, application_id: int, step: int) -> tuple[str, str]:
    target = screenshot_dir / str(application_id) / f"step-{step:03}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    image = page.screenshot(path=str(target), full_page=True)
    if image is None:
        image = target.read_bytes()
    data_url = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    return str(target), data_url


def _buttons(page: Any) -> list[dict[str, Any]]:
    return page.evaluate(
        """() => [...document.querySelectorAll('button, input[type=submit], input[type=button]')]
          .map((el, index) => ({index, el, text: (el.innerText || el.value || el.getAttribute('aria-label') || '').trim()}))
          .filter(item => !item.el.disabled && (item.el.offsetWidth || item.el.offsetHeight || item.el.getClientRects().length))
          .map(({index, text}) => ({index, text}))"""
    )


def _validation_errors(page: Any) -> list[str]:
    return page.evaluate(
        """() => [...document.querySelectorAll('[aria-invalid="true"], [role="alert"], '
          + '.error, .errors, .field-error, .validation-error')]
          .filter(el => el.offsetWidth || el.offsetHeight || el.getClientRects().length)
          .map(el => (el.innerText || el.getAttribute('aria-label') || '').trim()).filter(Boolean)"""
    )


def _fill_control(page: Any, field: dict[str, Any], answer: str) -> tuple[bool, str]:
    locator = page.locator(_FIELD_SELECTORS).nth(field["index"])
    kind = field["type"]
    if kind == "file":
        return False, "resume_upload"
    if field["tag"] == "select":
        option = _match_option(answer, field.get("options", []))
        if option is None:
            return False, "option_not_matched"
        locator.select_option(option["value"])
        return True, option["label"]
    if kind in {"radio", "checkbox"}:
        normalized_answer = _normalize(answer)
        if kind == "checkbox" and len(field.get("group_indices", [])) > 1:
            matched_options = []
            for index in field["group_indices"]:
                candidate_field = next(
                    (item for item in extract_form_fields(page) if item["index"] == index),
                    None,
                )
                if candidate_field is None:
                    continue
                option_text = str(candidate_field.get("label", ""))
                group_label = str(candidate_field.get("group_label") or "")
                option_label = option_text.replace(group_label, "", 1).strip() if group_label else option_text
                if _normalize(option_label) in normalized_answer or _similarity(answer, option_label) >= 0.78:
                    matched_options.append((index, option_label))
            if not matched_options:
                return False, "option_not_matched"
            selected = {index for index, _ in matched_options}
            for index in field["group_indices"]:
                control = page.locator(_FIELD_SELECTORS).nth(index)
                control.check() if index in selected else control.uncheck()
            return True, ", ".join(label for _, label in matched_options)
        if kind == "checkbox" and normalized_answer in {"yes", "true", "1", "i agree", "agree"}:
            locator.check()
            return True, "checked"
        if kind == "checkbox" and normalized_answer in {"no", "false", "0"}:
            locator.uncheck()
            return True, "unchecked"
        if kind == "radio":
            label = str(field.get("label", ""))
            group_label = str(field.get("group_label") or "")
            option_label = label.replace(group_label, "", 1).strip() if group_label else label
            if _similarity(answer, label) >= 0.78 or _normalize(answer) in _normalize(label):
                locator.check()
                return True, option_label
            for index in field.get("group_indices", []):
                candidate_field = next(
                    (item for item in extract_form_fields(page) if item["index"] == index),
                    None,
                )
                if candidate_field is None:
                    continue
                option_text = candidate_field.get("label", "")
                option_group = str(candidate_field.get("group_label") or "")
                option_label = option_text.replace(option_group, "", 1).strip() if option_group else option_text
                option_value = candidate_field.get("value", "")
                if (
                    max(_similarity(answer, option_label), _similarity(answer, option_value)) >= 0.72
                    or _normalize(answer) in _normalize(option_label)
                    or _normalize(answer) in _normalize(option_value)
                ):
                    page.locator(_FIELD_SELECTORS).nth(index).check()
                    return True, option_label or option_value
        return False, "option_not_matched"
    if kind in {"text", "email", "tel", "url", "search", "number", "date", "textarea"}:
        locator.fill(answer)
        return True, answer
    return False, "unsupported_control"


def _persist_answer(
    db: Session, application: Application, question: str, answer: str, source: str
) -> None:
    previous = db.scalar(
        select(ApplicationAnswer).where(
            ApplicationAnswer.application_id == application.id,
            ApplicationAnswer.question == question,
        )
    )
    if previous is None:
        db.add(
            ApplicationAnswer(
                application_id=application.id,
                question=question,
                answer=answer,
                source=source,
            )
        )
    else:
        previous.answer, previous.source = answer, source
    db.flush()


def _pause(
    db: Session,
    application: Application,
    page: Any,
    screenshot: str,
    *,
    action_type: str,
    title: str,
    message: str,
    question: str = "",
    field: dict[str, Any] | None = None,
    suggestion: str | None = None,
) -> dict[str, Any]:
    snapshots = list(application.form_snapshots or [])
    if snapshots:
        latest = dict(snapshots[-1])
        latest["fields"] = extract_form_fields(page)
        screenshot_path = latest.get("screenshot")
        if screenshot_path:
            try:
                image = page.screenshot(path=screenshot_path, full_page=True)
                if image is None:
                    image = Path(screenshot_path).read_bytes()
                screenshot = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
            except Exception:
                pass
        snapshots[-1] = latest
        application.form_snapshots = snapshots
    action = create_pending_action(
        db,
        application_id=application.id,
        action_type=action_type,
        title=title,
        message=message,
        details={
            "question": question,
            "field": field or {},
            "url": str(getattr(page, "url", "")),
        },
        screenshot=screenshot,
        ai_suggestion=suggestion,
    )
    application.form_state = {
        **(application.form_state or {}),
        "status": "paused",
        "step": int((application.form_state or {}).get("step", 1)),
        "pending_action_id": action.id,
    }
    return {"status": "paused", "pending_action_id": action.id, "message": message}


def run_form_step(
    db: Session,
    application: Application,
    page: Any,
    screenshot_dir: Path,
    ai_provider: AIProvider | None = None,
) -> dict[str, Any]:
    """Fill safe controls, traverse multi-step forms, and stop before sensitive decisions/submission."""
    state = dict(application.form_state or {})
    step = int(state.get("step", 1))
    profile = db.scalar(select(Profile).order_by(Profile.id).limit(1))
    entries = list(db.scalars(select(QABank).order_by(QABank.id)))
    resume = db.scalar(
        select(Resume).where(Resume.is_primary.is_(True)).order_by(Resume.id.desc()).limit(1)
    )
    resume_path = resume.file_path if resume is not None else ""
    resume_name = resume.original_filename if resume is not None else ""
    tailored_path = Path(str(state.get("tailored_resume_path") or ""))
    if tailored_path.is_file():
        resume_path = str(tailored_path)
        resume_name = tailored_path.name
    for _ in range(20):
        fields = extract_form_fields(page)
        state["last_url"] = str(page.url)
        application.form_state = {**state, "step": step}
        snapshot_path, screenshot_data = _screenshot(page, screenshot_dir, application.id, step)
        snapshot = {
            "step": step,
            "url": str(page.url),
            "fields": fields,
            "screenshot": snapshot_path,
            "validation_errors": [],
        }
        snapshots = list(application.form_snapshots or [])
        existing_index = next(
            (
                index
                for index in range(len(snapshots) - 1, -1, -1)
                if snapshots[index].get("step") == step
                and snapshots[index].get("url") == str(page.url)
            ),
            None,
        )
        if existing_index is None:
            snapshots.append(snapshot)
            snapshot_index = len(snapshots) - 1
        else:
            snapshots[existing_index] = snapshot
            snapshot_index = existing_index
        application.form_snapshots = snapshots

        processed_groups: set[str] = set()
        for field in fields:
            label = str(
                field.get("group_label") or field.get("label") or field.get("name") or field.get("id") or ""
            ).strip()
            if field["type"] in {"radio", "checkbox"} and field.get("group_indices"):
                group_key = f"{field['type']}:{field.get('name')}:{label}"
                if group_key in processed_groups:
                    continue
                processed_groups.add(group_key)
            if not label:
                if (
                    field["type"] == "file"
                    and _is_resume_field(field, label)
                    and resume_path
                    and Path(resume_path).is_file()
                ):
                    page.locator(_FIELD_SELECTORS).nth(field["index"]).set_input_files(resume_path)
                    _persist_answer(db, application, "Resume upload", resume_name, "resume")
                    continue
                if field["type"] == "file":
                    return _pause(
                        db, application, page, screenshot_data,
                        action_type="file_upload_required", title="File upload needs review",
                        message="Upload the requested file manually in the browser.",
                        field=field,
                    )
                if field.get("required"):
                    return _pause(
                        db, application, page, screenshot_data,
                        action_type="form_review", title="Unlabeled required field",
                        message="Review this required field and provide an answer.",
                        field=field,
                    )
                continue
            previous_answer = db.scalar(
                select(ApplicationAnswer).where(
                    ApplicationAnswer.application_id == application.id,
                    ApplicationAnswer.question == label,
                    ApplicationAnswer.source == "manual",
                )
            )
            if previous_answer is not None:
                continue
            if field["type"] == "file":
                if field.get("value"):
                    _persist_answer(db, application, label, "Uploaded file", "manual")
                    continue
                if (
                    _is_resume_field(field, label)
                    and resume_path
                    and Path(resume_path).is_file()
                ):
                    page.locator(_FIELD_SELECTORS).nth(field["index"]).set_input_files(resume_path)
                    _persist_answer(db, application, label, resume_name, "resume")
                    continue
                return _pause(
                    db, application, page, screenshot_data,
                    action_type="file_upload_required", title="File upload needs review",
                    message="Upload the requested file manually in the browser.",
                    question=label, field=field,
                )
            if _SENSITIVE.search(label):
                return _pause(
                    db, application, page, screenshot_data,
                    action_type="sensitive_question", title="Sensitive application question",
                    message="Review and answer this sensitive question yourself.",
                    question=label, field=field,
                )
            match, _entry = match_answer(label, profile, entries, ai_provider)
            if match is None or match.confidence < 0.8:
                if field.get("required"):
                    return _pause(
                        db, application, page, screenshot_data,
                        action_type="low_confidence_answer", title="Application answer needs review",
                        message="No sufficiently reliable saved answer matched this required field.",
                        question=label, field=field,
                    )
                continue
            filled, selected = _fill_control(page, field, match.answer)
            if not filled:
                return _pause(
                    db, application, page, screenshot_data,
                    action_type="option_match_review", title="Review application option",
                    message="The saved answer could not be matched confidently to a form option.",
                    question=label, field=field, suggestion=match.answer,
                )
            _persist_answer(db, application, label, selected, match.source)

        errors = _validation_errors(page)
        snapshot_path, screenshot_data = _screenshot(page, screenshot_dir, application.id, step)
        current_fields = extract_form_fields(page)
        snapshots = list(application.form_snapshots)
        snapshots[snapshot_index] = {
            **snapshots[snapshot_index],
            "fields": current_fields,
            "validation_errors": errors,
            "screenshot": snapshot_path,
        }
        application.form_snapshots = snapshots
        buttons = _buttons(page)
        submit = next(
            (item for item in buttons if re.search(r"\b(submit|apply|send application)\b", item["text"], re.I)),
            None,
        )
        next_button = next(
            (item for item in buttons if re.search(r"\b(next|continue|save and continue)\b", item["text"], re.I)),
            None,
        )
        if errors:
            return _pause(
                db, application, page, screenshot_data,
                action_type="form_validation_error", title="Application form validation error",
                message="The form reports validation errors. Review them before continuing: "
                + "; ".join(errors[:5]),
                question=errors[0],
            )
        if submit is not None:
            return _pause(
                db, application, page, screenshot_data,
                action_type="submission_confirmation", title="Review before submitting",
                message="The application is ready. Review the screenshot and explicitly approve submission.",
                question="Submit this application?",
            )
        if next_button is not None:
            page.locator("button, input[type=submit], input[type=button]").nth(
                next_button["index"]
            ).click()
            try:
                page.wait_for_load_state("domcontentloaded", timeout=1500)
            except Exception:
                pass
            post_click_errors = _validation_errors(page)
            if post_click_errors:
                error_step = step + 1
                path, screenshot_data = _screenshot(
                    page, screenshot_dir, application.id, error_step
                )
                application.form_snapshots = [
                    *(application.form_snapshots or []),
                    {
                        "step": error_step,
                        "url": str(page.url),
                        "fields": extract_form_fields(page),
                        "screenshot": path,
                        "validation_errors": post_click_errors,
                    },
                ]
                application.form_state = {
                    **(application.form_state or {}),
                    "step": error_step,
                    "last_url": str(page.url),
                }
                return _pause(
                    db, application, page, screenshot_data,
                    action_type="form_validation_error", title="Application form validation error",
                    message="The form could not advance: " + "; ".join(post_click_errors[:5]),
                    question=post_click_errors[0],
                )
            step += 1
            state["step"] = step
            state["last_url"] = str(page.url)
            continue
        application.form_state = {"status": "ready", "step": step, "last_url": str(page.url)}
        return {"status": "ready", "step": step}
    application.form_state = {"status": "paused", "step": step, "last_url": str(page.url)}
    return {"status": "paused", "message": "Stopped after the 20-step safety limit."}


def apply_human_answer(
    db: Session,
    application: Application,
    page: Any,
    action: PendingAction,
    answer: str,
    screenshot_dir: Path,
    ai_provider: AIProvider | None = None,
) -> dict[str, Any]:
    if action.action_type == "submission_confirmation":
        if answer.strip().casefold() not in {"submit", "yes", "confirm", "approve"}:
            application.form_state = {
                **(application.form_state or {}),
                "status": "ready_to_submit",
                "pending_action_id": None,
            }
            return {"status": "ready", "message": "Submission was not approved."}
        buttons = _buttons(page)
        target = next(
            (button for button in buttons if re.search(r"\b(submit|apply|send application)\b", button["text"], re.I)),
            None,
        )
        if target is None:
            return {"status": "paused", "message": "The submit button is no longer available."}
        page.locator("button, input[type=submit], input[type=button]").nth(target["index"]).click()
        path, _ = _screenshot(page, screenshot_dir, application.id, int((application.form_state or {}).get("step", 1)) + 1)
        application.form_snapshots = [
            *(application.form_snapshots or []),
            {"step": len(application.form_snapshots or []) + 1, "url": str(page.url), "fields": [], "screenshot": path, "submitted": True},
        ]
        application.status = "applied"
        application.applied_at = datetime.now(timezone.utc)
        application.form_state = {"status": "submitted", "submitted": True}
        return {"status": "submitted"}
    field = (action.details or {}).get("field") or {}
    if answer.strip() and field.get("index") is not None:
        filled, _ = _fill_control(page, field, answer)
        if not filled:
            return {"status": "paused", "message": "The response did not match a supported control."}
        _persist_answer(
            db, application, str((action.details or {}).get("question") or action.title),
            answer, "manual",
        )
    application.form_state = {
        **(application.form_state or {}),
        "status": "running",
        "pending_action_id": None,
    }
    return run_form_step(db, application, page, screenshot_dir, ai_provider)
