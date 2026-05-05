from typing import Any, Dict, Type

from .base import BaseProvider
from .bytefor import ByteforProvider
from .mock import MockProvider
from .volcengine import VolcengineProvider
from .yobox import YoboxProvider


PROVIDER_TYPES: Dict[str, Type[BaseProvider]] = {
    "mock": MockProvider,
    "volcengine": VolcengineProvider,
    "yobox": YoboxProvider,
    "bytefor": ByteforProvider,
}


def get_provider(config: Dict[str, Any]) -> BaseProvider:
    provider_type = config.get("type")
    cls = PROVIDER_TYPES.get(provider_type)
    if cls is None:
        cls = BaseProvider
    return cls(config)


def defaults_for(provider_type: str) -> Dict[str, Any]:
    cls = PROVIDER_TYPES.get(provider_type, BaseProvider)
    return {
        "base_url": cls.default_base_url,
        "models": list(cls.default_models),
    }
