from backend.app.schemas.resume import CoverLetterDraft


def create_cover_letter_placeholder(*, resume_id: int, job_title: str, company: str, job_description: str = "") -> CoverLetterDraft:
    return CoverLetterDraft()
