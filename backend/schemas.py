from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ProviderPayload(BaseModel):
    name: str
    type: str
    base_url: str = ""
    api_key: Optional[str] = None
    enabled: bool = True
    models: List[str] = Field(default_factory=list)
    extra: Dict[str, Any] = Field(default_factory=dict)


class GeneratePayload(BaseModel):
    provider_id: int
    model: str
    prompt: str
    duration: int = 5
    image_file_ids: List[int] = Field(default_factory=list)
    video_file_ids: List[int] = Field(default_factory=list)
    extra_params: Dict[str, Any] = Field(default_factory=dict)
