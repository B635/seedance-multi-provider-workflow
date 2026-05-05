import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from ..config import get_provider_api_key


TERMINAL_STATUSES = {"succeeded", "failed", "canceled", "expired"}


@dataclass
class ProviderCreateResult:
    provider_task_id: str
    status: str = "running"
    progress: Optional[int] = None
    video_url: Optional[str] = None
    last_frame_url: Optional[str] = None
    error_category: Optional[str] = None
    error_message: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None


@dataclass
class ProviderQueryResult:
    status: str
    progress: Optional[int] = None
    video_url: Optional[str] = None
    last_frame_url: Optional[str] = None
    error_category: Optional[str] = None
    error_message: Optional[str] = None
    raw: Optional[Dict[str, Any]] = None


class ProviderRuntimeError(Exception):
    def __init__(
        self,
        category: str,
        message: str,
        status_code: int = 502,
        raw: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.category = category
        self.message = message
        self.status_code = status_code
        self.raw = raw or {}


class BaseProvider:
    provider_type = "base"
    display_name = "Base"
    default_base_url = ""
    default_models: List[str] = []
    supports_image_ref = False
    supports_video_ref = False
    supports_audio_ref = False
    duration_min = 4
    duration_max = 15
    duration_step = 1
    ratios: List[str] = []
    resolutions: List[str] = []
    supports_seed = False
    supports_watermark = False
    supports_generate_audio = False
    supports_return_last_frame = False
    supports_reference_mode = False
    generation_modes: List[str] = []

    def __init__(self, config: Dict[str, Any]) -> None:
        self.config = config
        self.base_url = (config.get("base_url") or self.default_base_url).rstrip("/")
        self.api_key = config.get("api_key") or get_provider_api_key(self.provider_type)
        self.extra = config.get("extra") or {}
        self.models = config.get("models") or list(self.default_models)

    def capabilities(self) -> Dict[str, Any]:
        return {
            "supports_image_ref": self.supports_image_ref,
            "supports_video_ref": self.supports_video_ref,
            "supports_audio_ref": self.supports_audio_ref,
            "duration_min": self.duration_min,
            "duration_max": self.duration_max,
            "duration_step": self.duration_step,
            "ratios": list(self.ratios),
            "resolutions": list(self.resolutions),
            "supports_seed": self.supports_seed,
            "supports_watermark": self.supports_watermark,
            "supports_generate_audio": self.supports_generate_audio,
            "supports_return_last_frame": self.supports_return_last_frame,
            "supports_reference_mode": self.supports_reference_mode,
            "generation_modes": list(self.generation_modes),
            "models": self.models,
        }

    def create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> ProviderCreateResult:
        raise ProviderRuntimeError("provider_error", "driver 未实现", 501)

    def preview_create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        raise ProviderRuntimeError("provider_error", "driver 未实现", 501)

    def query_task(self, provider_task_id: str, task: Dict[str, Any]) -> ProviderQueryResult:
        raise ProviderRuntimeError("provider_error", "driver 未实现", 501)

    def health_check(self) -> Dict[str, Any]:
        if self.provider_type != "mock" and not self.api_key:
            return {
                "ok": False,
                "category": "auth_error",
                "message": "API Key 未配置",
            }
        return {
            "ok": True,
            "category": None,
            "message": "配置格式正常",
        }

    def public_file_url(self, file_item: Dict[str, Any]) -> str:
        public_base_url = (self.extra.get("public_base_url") or "").rstrip("/")
        if not public_base_url:
            raise ProviderRuntimeError(
                "content_error",
                "参考素材需要在供应商配置里设置 public_base_url，供供应商公网拉取",
                400,
            )
        return "{}/refs/{}".format(public_base_url, file_item["stored_name"])


def http_json(
    method: str,
    url: str,
    api_key: str = "",
    body: Optional[Dict[str, Any]] = None,
    timeout: int = 60,
) -> Tuple[int, Dict[str, Any]]:
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if api_key:
        headers["Authorization"] = "Bearer {}".format(api_key)

    request = urllib.request.Request(url=url, method=method.upper(), data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return response.status, _json_or_text(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        payload = _json_or_text(raw)
        category = "auth_error" if exc.code in (401, 403) else "provider_error"
        raise ProviderRuntimeError(category, _extract_error(payload), exc.code, payload)
    except urllib.error.URLError as exc:
        raise ProviderRuntimeError("provider_error", "网络连接失败：{}".format(exc.reason), 502)


def _json_or_text(raw: str) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
        return {"data": parsed}
    except json.JSONDecodeError:
        return {"text": raw}


def _extract_error(payload: Dict[str, Any]) -> str:
    for key in ("message", "error", "detail", "msg"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
        if isinstance(value, dict):
            nested = value.get("message") or value.get("msg")
            if nested:
                return str(nested)
    return "供应商接口返回错误"


def classify_content_error(message: str) -> str:
    text = message.lower()
    keywords = ("policy", "content", "safety", "face", "违规", "真人", "审核")
    return "content_error" if any(keyword in text for keyword in keywords) else "provider_error"
