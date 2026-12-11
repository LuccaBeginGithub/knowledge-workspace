from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    parameters: dict
    data_dir: Path
    chat_key: str = field(default="", repr=False)
    model_name: str = ""
    qdrant_url: str = field(default="http://127.0.0.1:6333", repr=False)
    langfuse_public_key: str = field(default="", repr=False)
    langfuse_secret_key: str = field(default="", repr=False)
    langfuse_host: str = field(default="", repr=False)

    @property
    def chat_configured(self) -> bool:
        return bool(self.chat_key and self.model_name)

    @property
    def workspace_models(self) -> list[str]:
        if not self.chat_configured:
            return []
        return list(dict.fromkeys([self.model_name, *self.parameters["agent"].get("workspace_models", [])]))


def load_settings(root: Path = ROOT) -> Settings:
    with (root / "config.yaml").open(encoding="utf-8") as handle:
        parameters = yaml.safe_load(handle)
    env_file = root / ".env"
    values = dotenv_values(env_file, interpolate=False) if env_file.is_file() else {}
    defaults = Settings(parameters, root / "data")
    return Settings(
        parameters=parameters,
        data_dir=defaults.data_dir,
        chat_key=(values.get("OPENROUTER_API_KEY") or "").strip(),
        model_name=(values.get("MODEL_NAME") or "").strip(),
        qdrant_url=(values.get("QDRANT_URL") or "").strip() or defaults.qdrant_url,
        langfuse_public_key=(values.get("LANGFUSE_PUBLIC_KEY") or "").strip(),
        langfuse_secret_key=(values.get("LANGFUSE_SECRET_KEY") or "").strip(),
        langfuse_host=(values.get("LANGFUSE_HOST") or "").strip(),
    )
