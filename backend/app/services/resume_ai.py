from backend.app.schemas.resume import StructuredResume
from backend.app.services.ai_provider import AIProvider
from backend.app.services.resume import parse_structured_json


class ResumeAIConverter:
    def __init__(self, provider: AIProvider):
        self.provider = provider

    def convert(self, resume_text: str) -> StructuredResume:
        prompt = (
            "Convert the following resume into valid JSON matching exactly this shape: "
            '{"contact":{"full_name":"","email":"","phone":"","location":"","linkedin_url":"","portfolio_url":""},'
            '"headline":"","summary":"","experience":[{"title":"","company":"","location":"","start_date":"","end_date":"","bullets":[]}],'
            '"education":[{"degree":"","institution":"","location":"","start_date":"","end_date":"","details":[]}],'
            '"projects":[{"name":"","description":"","url":"","technologies":[]}],'
            '"skills":[],"certifications":[{"name":"","issuer":"","date":"","url":""}],'
            '"languages":[{"language":"","proficiency":""}]}. '
            "Do not invent facts, omit unknown fields rather than guessing, and return JSON only.\n\n"
            f"RESUME:\n{resume_text[:12000]}"
        )
        data = self.provider.generate_json(prompt)
        return StructuredResume.model_validate(data)
