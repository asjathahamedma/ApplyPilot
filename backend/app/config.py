import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


def _default_app_data_dir() -> Path:
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "ApplyPilot"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APPLYPILOT_", extra="ignore")

    app_data_dir: Path = Field(default_factory=_default_app_data_dir)
    database_url: str | None = None

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        database_path = (self.app_data_dir / "applypilot.db").resolve()
        return URL.create("sqlite", database=str(database_path)).render_as_string(
            hide_password=False
        )


settings = Settings()
settings.app_data_dir.mkdir(parents=True, exist_ok=True)
