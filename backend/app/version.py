from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import tomllib


def _project_version() -> str:
    project_file = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if project_file.is_file():
        with project_file.open("rb") as file:
            return str(tomllib.load(file)["project"]["version"])

    try:
        return version("applypilot")
    except PackageNotFoundError:
        raise RuntimeError("ApplyPilot version metadata is missing.") from None


APP_VERSION = _project_version()
