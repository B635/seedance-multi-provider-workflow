import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - dependency is declared, fallback keeps imports safe.
    load_dotenv = None


ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"

if load_dotenv is not None:
    load_dotenv(ENV_PATH)


PROVIDER_API_KEY_ENV = {
    "volcengine": "VOLCENGINE_API_KEY",
    "yobox": "YOBOX_API_KEY",
    "bytefor": "BYTEFOR_API_KEY",
}


def get_provider_api_key(provider_type: str) -> str:
    env_name = PROVIDER_API_KEY_ENV.get(provider_type)
    if not env_name:
        return ""
    return os.getenv(env_name, "").strip()
