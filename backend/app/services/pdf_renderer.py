from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape


TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates"


def render_resume_html(resume: Any) -> str:
    data = resume.model_dump() if hasattr(resume, "model_dump") else dict(resume)
    environment = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(("html", "xml")),
    )
    template = environment.get_template("resume_template.html")
    contact = data.get("contact", {})
    return template.render(
        full_name=contact.get("full_name", ""),
        email=contact.get("email", ""),
        phone=contact.get("phone", ""),
        location=contact.get("location", ""),
        headline=data.get("headline", ""),
        summary=data.get("summary", ""),
        resume=data,
    )


def render_resume_pdf(resume: Any, output_path: str | Path | None = None) -> bytes:
    html = render_resume_html(resume)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Install playwright and a Chromium browser to render PDFs") from exc

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        page.set_content(html, wait_until="networkidle")
        pdf_bytes = page.pdf(
            format="A4",
            print_background=True,
            margin={"top": "12mm", "right": "12mm", "bottom": "12mm", "left": "12mm"},
        )
        browser.close()
    if output_path is not None:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pdf_bytes)
    return pdf_bytes
