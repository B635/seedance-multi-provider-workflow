import base64

from typing import Any, Dict, List

from .base import (
    BaseProvider,
    ProviderCreateResult,
    ProviderQueryResult,
    ProviderRuntimeError,
    classify_content_error,
    http_json,
)


class VolcengineProvider(BaseProvider):
    provider_type = "volcengine"
    display_name = "火山引擎 ARK"
    default_base_url = "https://ark.cn-beijing.volces.com/api/v3"
    default_models = ["doubao-seedance-2-0-260128", "doubao-seedance-2-0-fast-260128"]
    supports_image_ref = True
    supports_video_ref = True
    supports_audio_ref = True
    ratios = ["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
    resolutions = ["480p", "720p", "1080p"]
    supports_seed = True
    supports_watermark = True
    supports_generate_audio = True
    supports_return_last_frame = True

    max_reference_images = 9
    max_reference_videos = 3
    max_reference_audios = 3
    max_request_body_bytes = 64 * 1024 * 1024

    def create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> ProviderCreateResult:
        body = self.build_create_body(req, files)
        _, payload = http_json(
            "POST",
            "{}/contents/generations/tasks".format(self.base_url),
            self.api_key,
            body,
        )
        task_id = payload.get("id") or payload.get("task_id")
        if not task_id:
            raise ProviderRuntimeError("provider_error", "火山返回中缺少任务 ID", 502, payload)
        return ProviderCreateResult(
            provider_task_id=str(task_id),
            status=_map_status(payload.get("status", "running")),
            progress=None,
            raw=payload,
        )

    def preview_create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        body = self.build_create_body(req, files, preview=True)
        return {
            "method": "POST",
            "url": "{}/contents/generations/tasks".format(self.base_url),
            "headers": {"Authorization": "Bearer ***", "Content-Type": "application/json"},
            "body": body,
        }

    def build_create_body(
        self,
        req: Dict[str, Any],
        files: Dict[str, List[Dict[str, Any]]],
        preview: bool = False,
    ) -> Dict[str, Any]:
        extra_params = req.get("extra_params", {})
        image_urls = extra_params.get("image_urls", [])
        video_urls = extra_params.get("video_urls", [])
        audio_urls = extra_params.get("audio_urls", [])
        self._validate_reference_counts(files, image_urls, video_urls, audio_urls)

        content: List[Dict[str, Any]] = [{"type": "text", "text": req["prompt"]}]
        for item in files.get("images", []):
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": self.preview_image_url(item) if preview else self.base64_image_url(item)},
                    "role": "reference_image",
                }
            )
        for item in files.get("videos", []):
            content.append(
                {
                    "type": "video_url",
                    "video_url": {"url": self.public_file_url(item)},
                    "role": "reference_video",
                }
            )

        for url in image_urls:
            content.append({"type": "image_url", "image_url": {"url": url}, "role": "reference_image"})
        for url in video_urls:
            content.append({"type": "video_url", "video_url": {"url": url}, "role": "reference_video"})
        for url in audio_urls:
            content.append({"type": "audio_url", "audio_url": {"url": url}, "role": "reference_audio"})

        body: Dict[str, Any] = {
            "model": req["model"],
            "content": content,
            "duration": req["duration"],
        }
        for key in ("ratio", "resolution", "seed", "watermark", "generate_audio", "return_last_frame"):
            if key in extra_params:
                body[key] = extra_params[key]
        return body

    def base64_image_url(self, file_item: Dict[str, Any]) -> str:
        raw = self._read_file(file_item)
        estimated_size = (len(raw) * 4 // 3) + 1024
        if estimated_size > self.max_request_body_bytes:
            raise ProviderRuntimeError("content_error", "图片 Base64 后请求体可能超过 64 MB，请改用公网 URL", 400)
        encoded = base64.b64encode(raw).decode("ascii")
        return "data:{};base64,{}".format(file_item["mime_type"], encoded)

    def preview_image_url(self, file_item: Dict[str, Any]) -> str:
        return "data:{};base64,<{} bytes omitted in preview>".format(
            file_item["mime_type"],
            file_item["size"],
        )

    def _validate_reference_counts(
        self,
        files: Dict[str, List[Dict[str, Any]]],
        image_urls: List[str],
        video_urls: List[str],
        audio_urls: List[str],
    ) -> None:
        image_count = len(files.get("images", [])) + len(image_urls)
        video_count = len(files.get("videos", [])) + len(video_urls)
        audio_count = len(audio_urls)
        if image_count > self.max_reference_images:
            raise ProviderRuntimeError("content_error", "seedance 2.0 最多支持 9 张参考图", 400)
        if video_count > self.max_reference_videos:
            raise ProviderRuntimeError("content_error", "seedance 2.0 最多支持 3 个参考视频", 400)
        if audio_count > self.max_reference_audios:
            raise ProviderRuntimeError("content_error", "seedance 2.0 最多支持 3 段参考音频 URL", 400)

        local_image_size = sum(item.get("size", 0) for item in files.get("images", []))
        estimated_body_size = (local_image_size * 4 // 3) + len(str(image_urls + video_urls + audio_urls).encode("utf-8"))
        if estimated_body_size > self.max_request_body_bytes:
            raise ProviderRuntimeError("content_error", "图片 Base64 后请求体可能超过 64 MB，请减少图片或改用公网 URL", 400)

    def _read_file(self, file_item: Dict[str, Any]) -> bytes:
        try:
            with open(file_item["path"], "rb") as handle:
                return handle.read()
        except OSError as exc:
            raise ProviderRuntimeError("content_error", "读取本地参考图失败：{}".format(exc), 400)

    def query_task(self, provider_task_id: str, task: Dict[str, Any]) -> ProviderQueryResult:
        _, payload = http_json(
            "GET",
            "{}/contents/generations/tasks/{}".format(self.base_url, provider_task_id),
            self.api_key,
        )
        status = _map_status(payload.get("status", "running"))
        content = payload.get("content") or {}
        error = payload.get("error") or {}
        message = error.get("message") if isinstance(error, dict) else None
        return ProviderQueryResult(
            status=status,
            progress=None,
            video_url=content.get("video_url") or payload.get("video_url"),
            last_frame_url=content.get("last_frame_url") or payload.get("last_frame_url"),
            error_category=classify_content_error(message or "") if status == "failed" else None,
            error_message=message,
            raw=payload,
        )

    def health_check(self) -> Dict[str, Any]:
        if not self.api_key:
            return {"ok": False, "category": "auth_error", "message": "API Key 未配置"}
        try:
            http_json("GET", "{}/models".format(self.base_url), self.api_key, timeout=20)
            return {"ok": True, "category": None, "message": "火山鉴权通过"}
        except ProviderRuntimeError as exc:
            return {
                "ok": exc.category != "auth_error",
                "category": exc.category,
                "message": exc.message,
            }


def _map_status(status: str) -> str:
    value = (status or "").lower()
    mapping = {
        "queued": "pending",
        "running": "running",
        "succeeded": "succeeded",
        "failed": "failed",
        "cancelled": "canceled",
        "canceled": "canceled",
        "expired": "expired",
    }
    return mapping.get(value, "running")
