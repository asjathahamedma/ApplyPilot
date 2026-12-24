from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import PendingAction
from backend.app.platforms.linkedin.selectors import SELECTORS as LINKEDIN_SELECTORS
from backend.app.services.pending_actions import create_pending_action


@dataclass(frozen=True)
class AccountPlatform:
    id: str
    name: str
    login_url: str
    check_url: str
    authenticated_selectors: tuple[str, ...]
    login_selectors: tuple[str, ...]


def _linkedin_selectors(selector_name: str) -> tuple[str, ...]:
    selectors = LINKEDIN_SELECTORS[selector_name]
    return tuple(selector.strip() for selector in selectors.split(",") if selector.strip())


ACCOUNT_PLATFORMS = (
    AccountPlatform(
        id="linkedin",
        name="LinkedIn",
        login_url="https://www.linkedin.com/login",
        check_url="https://www.linkedin.com/feed/",
        authenticated_selectors=_linkedin_selectors("authenticated"),
        login_selectors=_linkedin_selectors("login"),
    ),
    AccountPlatform(
        id="indeed",
        name="Indeed",
        login_url="https://secure.indeed.com/auth",
        check_url="https://www.indeed.com/myjobs",
        authenticated_selectors=(
            "[data-testid='my-jobs']",
            "[data-testid='AccountMenu']",
        ),
        login_selectors=("form[action*='auth']", "input[name='__email']"),
    ),
    AccountPlatform(
        id="glassdoor",
        name="Glassdoor",
        login_url="https://www.glassdoor.com/profile/login_input.htm",
        check_url="https://www.glassdoor.com/member/home/",
        authenticated_selectors=(
            "[data-test='header-profile-menu']",
            "[data-test='profile-menu']",
        ),
        login_selectors=("form[action*='login']", "input[name='username']"),
    ),
    AccountPlatform(
        id="reed",
        name="Reed",
        login_url="https://www.reed.co.uk/account/signin",
        check_url="https://www.reed.co.uk/account",
        authenticated_selectors=(
            "[data-testid='account-menu']",
            "a[href*='/account/profile']",
        ),
        login_selectors=("form[action*='signin']", "input[name='email']"),
    ),
    AccountPlatform(
        id="topjobs_lk",
        name="TopJobs.lk",
        login_url="https://www.topjobs.lk/",
        check_url="https://www.topjobs.lk/",
        authenticated_selectors=(
            "a[href*='profile']",
            "a[href*='logout']",
        ),
        login_selectors=("form[action*='login']", "input[type='password']"),
    ),
)

_PLATFORMS_BY_ID = {platform.id: platform for platform in ACCOUNT_PLATFORMS}
_CAPTCHA_SELECTORS = (
    "iframe[src*='captcha']",
    "iframe[title*='captcha' i]",
    "[id*='captcha' i]",
    "[class*='captcha' i]",
    "[data-sitekey]",
)


class LoginRequiredError(RuntimeError):
    def __init__(self, platform: str):
        self.platform = platform
        super().__init__(f"Sign in to {get_platform(platform).name} to continue.")


def get_platform(platform: str) -> AccountPlatform:
    try:
        return _PLATFORMS_BY_ID[platform]
    except KeyError as exc:
        raise ValueError(f"Unsupported account platform: {platform}") from exc


def _visible(page: Any, selectors: tuple[str, ...]) -> bool:
    for selector in selectors:
        try:
            locator = page.locator(selector)
            if locator.count() and locator.first.is_visible():
                return True
        except Exception:
            continue
    return False


def login_check(platform: str, page: Any) -> str:
    """Classify a login page without interacting with credentials or challenges."""
    account = get_platform(platform)
    if _visible(page, _CAPTCHA_SELECTORS):
        return "verification_required"
    if _visible(page, account.authenticated_selectors):
        return "connected"

    current_url = str(getattr(page, "url", "")).lower()
    if _visible(page, account.login_selectors) or any(
        marker in current_url for marker in ("/login", "/signin", "/sign-in", "authwall")
    ):
        return "login_required"
    return "unknown"


def create_login_required_action(
    db: Session,
    platform: str,
    application_id: int | None = None,
    action_type: str = "login_required",
) -> PendingAction:
    account = get_platform(platform)
    existing = db.scalar(
        select(PendingAction)
        .where(
            PendingAction.status == "pending",
            PendingAction.action_type == action_type,
            PendingAction.details["platform"].as_string() == account.id,
        )
        .order_by(PendingAction.id)
        .limit(1)
    )
    if existing is not None:
        return existing

    verification_required = action_type == "verification_required"
    return create_pending_action(
        db,
        application_id=application_id,
        action_type=action_type,
        title=(
            f"Complete verification for {account.name}"
            if verification_required
            else f"Sign in to {account.name}"
        ),
        message=(
            f"Complete the site's verification manually in the browser to continue with {account.name}."
            if verification_required
            else f"Open Accounts and complete sign-in to continue with {account.name}."
        ),
        details={"platform": account.id},
    )


def require_login(
    db: Session,
    platform: str,
    status: str,
    application_id: int | None = None,
) -> None:
    if status == "connected":
        return
    create_login_required_action(
        db,
        platform,
        application_id,
        action_type=status if status == "verification_required" else "login_required",
    )
    raise LoginRequiredError(platform)
