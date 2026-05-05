import datetime as dt
import uuid
from typing import Any, Dict, List

from .base import BaseProvider, ProviderCreateResult, ProviderQueryResult


class MockProvider(BaseProvider):
    provider_type = "mock"
    display_name = "Mock"
    default_base_url = "mock://local"
    default_models = ["mock-seedance-2.0"]
    supports_image_ref = True
    supports_video_ref = True
    supports_audio_ref = True
    ratios = ["16:9", "9:16", "1:1"]
    resolutions = ["480p", "720p"]

    def create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> ProviderCreateResult:
        return ProviderCreateResult(
            provider_task_id="mock-{}".format(uuid.uuid4().hex[:12]),
            status="running",
            progress=0,
            raw={
                "mock": True,
                "message": "Mock task accepted",
                "image_refs": [item["stored_name"] for item in files.get("images", [])],
                "video_refs": [item["stored_name"] for item in files.get("videos", [])],
            },
        )

    def query_task(self, provider_task_id: str, task: Dict[str, Any]) -> ProviderQueryResult:
        created_at = dt.datetime.fromisoformat(task["created_at"].replace("Z", "+00:00"))
        elapsed = max(0.0, (dt.datetime.now() - created_at).total_seconds())
        progress = min(100, int(elapsed * 20))
        if elapsed >= 5:
            return ProviderQueryResult(
                status="succeeded",
                progress=100,
                video_url="https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4",
                raw={"mock": True, "elapsed": elapsed, "provider_task_id": provider_task_id},
            )
        return ProviderQueryResult(
            status="running",
            progress=progress,
            raw={"mock": True, "elapsed": elapsed, "provider_task_id": provider_task_id},
        )

    def health_check(self) -> Dict[str, Any]:
        return {"ok": True, "category": None, "message": "Mock Provider 可用"}
