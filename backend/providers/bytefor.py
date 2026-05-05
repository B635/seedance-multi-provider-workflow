from typing import Any, Dict, List

from .base import (
    BaseProvider,
    ProviderCreateResult,
    ProviderQueryResult,
    ProviderRuntimeError,
    classify_content_error,
    http_json,
)


class ByteforProvider(BaseProvider):
    provider_type = "bytefor"
    display_name = "bytefor"
    default_base_url = "https://api.bytefor.com"
    default_models = ["seedance-2.0-fast", "seedance-2.0"]
    supports_image_ref = True
    supports_video_ref = True
    supports_audio_ref = True
    ratios = ["16:9", "9:16", "1:1", "4:3", "3:4", "21:9"]
    supports_reference_mode = True

    def create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> ProviderCreateResult:
        body = self.build_create_body(req, files)
        _, payload = http_json("POST", "{}{}".format(self.base_url, self._create_path()), self.api_key, body)
        data = _payload_data(payload)
        task_code = data.get("task_id") or data.get("taskId") or data.get("taskCode") or data.get("task_code")
        if not task_code:
            raise ProviderRuntimeError("provider_error", "bytefor 返回中缺少任务编号", 502, payload)
        return ProviderCreateResult(
            provider_task_id=str(task_code),
            status=_map_status(data.get("status", "pending")),
            progress=data.get("progress"),
            video_url=_first_openai_url(data),
            raw=payload,
        )

    def preview_create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        return {
            "method": "POST",
            "url": "{}{}".format(self.base_url, self._create_path()),
            "headers": {"Authorization": "Bearer ***", "Content-Type": "application/json"},
            "body": self.build_create_body(req, files),
        }

    def build_create_body(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        extra_params = req.get("extra_params", {})
        refs = [self.public_file_url(item) for item in files.get("images", [])]
        refs.extend(self.public_file_url(item) for item in files.get("videos", []))
        refs.extend(extra_params.get("image_urls", []))
        refs.extend(extra_params.get("video_urls", []))
        refs.extend(extra_params.get("audio_urls", []))
        if len(refs) > 12:
            raise ProviderRuntimeError("content_error", "bytefor 最多支持 12 个参考素材", 400)

        body: Dict[str, Any] = {
            "prompt": req["prompt"],
            "model": self._provider_model(req["model"]),
            "duration": "{}s".format(req["duration"]),
        }
        ratio = extra_params.get("ratio")
        reference_mode = extra_params.get("referenceMode") or extra_params.get("reference_mode")
        if self._api_style() == "native":
            if ratio:
                body["aspectRatio"] = ratio
            if reference_mode:
                body["referenceMode"] = reference_mode
        else:
            if ratio:
                body["size"] = ratio
            if reference_mode:
                body["reference_mode"] = reference_mode
        if refs:
            body["images"] = refs
        return body

    def query_task(self, provider_task_id: str, task: Dict[str, Any]) -> ProviderQueryResult:
        _, payload = http_json("GET", "{}{}".format(self.base_url, self._query_path(provider_task_id)), self.api_key)
        data = _payload_data(payload)
        status = _map_status(data.get("status"))
        message = data.get("error_msg") or data.get("errorMsg") or data.get("msg")
        return ProviderQueryResult(
            status=status,
            progress=data.get("progress"),
            video_url=_first_openai_url(data) or _first_native_video_url(data),
            error_category=classify_content_error(str(message)) if status == "failed" else None,
            error_message=str(message) if status == "failed" and message else None,
            raw=payload,
        )

    def health_check(self) -> Dict[str, Any]:
        if not self.api_key:
            return {"ok": False, "category": "auth_error", "message": "API Key 未配置"}
        try:
            http_json("GET", "{}{}".format(self.base_url, self._list_path()), self.api_key, timeout=20)
            return {"ok": True, "category": None, "message": "bytefor 鉴权通过"}
        except ProviderRuntimeError as exc:
            return {
                "ok": exc.category != "auth_error",
                "category": exc.category,
                "message": exc.message,
            }

    def _api_style(self) -> str:
        style = str(self.extra.get("api_style") or "openai").lower()
        return "native" if style == "native" else "openai"

    def _provider_model(self, model: str) -> str:
        if self._api_style() != "native":
            return model
        native_model_map = {
            "seedance-2.0-fast": "Seedance 2.0 Fast",
            "seedance-2.0": "Seedance 2.0 Pro",
        }
        return native_model_map.get(model, model)

    def _create_path(self) -> str:
        if self._api_style() == "native":
            return "/api/v1/generate"
        return "/v1/images/generations"

    def _query_path(self, provider_task_id: str) -> str:
        if self._api_style() == "native":
            return "/api/v1/task/{}".format(provider_task_id)
        return "/v1/images/generations/{}".format(provider_task_id)

    def _list_path(self) -> str:
        if self._api_style() == "native":
            return "/api/v1/tasks?limit=1"
        return "/v1/models"


def _map_status(status: Any) -> str:
    value = str(status or "").lower()
    mapping = {
        "pending": "pending",
        "queued": "pending",
        "running": "running",
        "processing": "running",
        "in_progress": "running",
        "completed": "succeeded",
        "success": "succeeded",
        "succeeded": "succeeded",
        "failed": "failed",
        "fail": "failed",
        "canceled": "canceled",
        "cancelled": "canceled",
        "expired": "expired",
    }
    return mapping.get(value, "running")


def _payload_data(payload: Dict[str, Any]) -> Dict[str, Any]:
    if payload.get("code") not in (None, 0, 200):
        raise ProviderRuntimeError("provider_error", payload.get("msg") or "bytefor 接口返回错误", 502, payload)
    data = payload.get("data")
    if isinstance(data, dict):
        return data
    return payload


def _first_openai_url(data: Dict[str, Any]) -> Any:
    items = data.get("data")
    if not isinstance(items, list):
        return None
    for item in items:
        if isinstance(item, dict) and item.get("url"):
            return item.get("url")
    return None


def _first_native_video_url(data: Dict[str, Any]) -> Any:
    files = data.get("files")
    if not isinstance(files, list):
        return None
    for item in files:
        if not isinstance(item, dict):
            continue
        if str(item.get("mimeType") or "").startswith("video/") or str(item.get("fileType") or "").startswith("video"):
            return item.get("fileUrl")
    return None
