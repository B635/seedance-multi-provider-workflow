from typing import Any, Dict, List

from .base import (
    BaseProvider,
    ProviderCreateResult,
    ProviderQueryResult,
    ProviderRuntimeError,
    classify_content_error,
    http_json,
)


class YoboxProvider(BaseProvider):
    provider_type = "yobox"
    display_name = "yobox"
    default_base_url = "https://api.yoboxai.com"
    default_models = ["seedance-2-official2", "seedance-2-official2-fast"]
    supports_image_ref = True
    supports_video_ref = True
    supports_audio_ref = True
    duration_min = 5
    ratios = ["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
    resolutions = ["480p", "720p"]
    generation_modes = ["auto", "text_to_video", "image_to_video", "first_last_frame", "multi_ref"]

    max_reference_images = 9
    max_reference_videos = 3
    max_reference_audios = 3
    supported_ratios = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16"}
    supported_resolutions = {"480p", "720p"}

    def create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> ProviderCreateResult:
        body = self.build_create_body(req, files)
        create_path = self.extra.get("create_path") or "/async/tasks"
        try:
            _, payload = http_json("POST", "{}{}".format(self.base_url, create_path), self.api_key, body)
        except ProviderRuntimeError as exc:
            if exc.status_code == 404:
                raise ProviderRuntimeError(
                    "provider_error",
                    "yobox 创建任务接口返回 404：请确认 base_url/create_path、账号 OpenAPI 权限或模型/mode 白名单",
                    502,
                    exc.raw,
                )
            raise
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        task_id = data.get("task_id") or data.get("id") or data.get("taskId")
        if not task_id:
            raise ProviderRuntimeError("provider_error", "yobox 返回中缺少任务 ID", 502, payload)
        return ProviderCreateResult(
            provider_task_id=str(task_id),
            status=_map_status(data.get("status", "SUBMITTED")),
            progress=data.get("progress"),
            raw=payload,
        )

    def preview_create_task(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        create_path = self.extra.get("create_path") or "/async/tasks"
        return {
            "method": "POST",
            "url": "{}{}".format(self.base_url, create_path),
            "headers": {"Authorization": "Bearer ***", "Content-Type": "application/json"},
            "body": self.build_create_body(req, files),
        }

    def build_create_body(self, req: Dict[str, Any], files: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        extra_params = req.get("extra_params", {})
        image_urls = [self.public_file_url(item) for item in files.get("images", [])]
        video_urls = [self.public_file_url(item) for item in files.get("videos", [])]
        image_urls.extend(extra_params.get("image_urls", []))
        video_urls.extend(extra_params.get("video_urls", []))
        audio_urls = list(extra_params.get("audio_urls", []))

        self._validate_reference_counts(image_urls, video_urls, audio_urls)
        self._validate_video_options(extra_params)
        mode = self._resolve_mode(extra_params.get("yobox_mode"), image_urls, video_urls, audio_urls)

        body: Dict[str, Any] = {
            "model": self._create_model_for_mode(req["model"], mode, video_urls, audio_urls),
            "mode": mode,
            "prompt": req["prompt"],
            "duration": req["duration"],
            "auto_review": True,
        }
        if mode == "image_to_video":
            self._validate_image_to_video(image_urls, video_urls, audio_urls)
            body["image_url"] = image_urls[0]
        elif mode == "first_last_frame":
            self._validate_first_last_frame(image_urls, video_urls, audio_urls)
            body["image_urls"] = image_urls
        elif mode == "multi_ref":
            self._validate_multi_ref(image_urls, video_urls, audio_urls)
            body["prompt"] = self._prompt_with_reference_tags(req["prompt"], image_urls, video_urls, audio_urls)
            if image_urls:
                body["image_urls"] = image_urls
            if video_urls:
                body["video_urls"] = video_urls
            if audio_urls:
                body["audio_urls"] = audio_urls
        elif image_urls or video_urls or audio_urls:
            raise ProviderRuntimeError("content_error", "yobox text_to_video 模式不能携带参考素材", 400)

        for key in ("ratio", "resolution", "webhook_url", "auto_review"):
            if key in extra_params:
                body[key] = extra_params[key]
        return body

    def query_task(self, provider_task_id: str, task: Dict[str, Any]) -> ProviderQueryResult:
        template = self.extra.get("query_path_template")
        if template:
            paths = [template.format(model=task["model"], task_id=provider_task_id)]
        else:
            paths = ["/async/tasks/{}".format(provider_task_id)]
            candidate_prefixes: List[str] = []
            explicit_prefix = self.extra.get("query_model_prefix")
            if explicit_prefix:
                candidate_prefixes.append(explicit_prefix)
            task_model = task.get("model")
            if task_model and task_model not in candidate_prefixes:
                candidate_prefixes.append(task_model)
            # 如果是 -fast 模型，也试一次非 -fast 变体（yobox 部分 mode 只接受非 -fast，可能把任务挪到那个桶里）
            if task_model and task_model.endswith("-fast"):
                alt = task_model[: -len("-fast")].rstrip("-")
                if alt and alt not in candidate_prefixes:
                    candidate_prefixes.append(alt)
            if "sora-2-pro" not in candidate_prefixes:
                candidate_prefixes.append("sora-2-pro")
            paths.extend("/async/tasks/{}:{}".format(prefix, provider_task_id) for prefix in candidate_prefixes)

        try:
            payload = self._query_first_available_path(paths)
        except ProviderRuntimeError as exc:
            if _is_task_not_exist(exc.raw):
                return ProviderQueryResult(
                    status=task.get("status") if task.get("status") not in {"failed", "expired", "canceled"} else "running",
                    progress=task.get("progress"),
                    raw=exc.raw,
                )
            raise

        outer_data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        inner_data = outer_data.get("data") if isinstance(outer_data.get("data"), dict) else outer_data
        status = _map_status(inner_data.get("status") or outer_data.get("status"))
        result_url = (
            inner_data.get("result_url")
            or inner_data.get("video_url")
            or outer_data.get("result_url")
            or outer_data.get("video_url")
            or _first_result_url(inner_data)
            or _first_result_url(outer_data)
        )
        message = inner_data.get("error") or inner_data.get("message") or outer_data.get("message")
        return ProviderQueryResult(
            status=status,
            progress=inner_data.get("progress") or outer_data.get("progress"),
            video_url=result_url,
            error_category=classify_content_error(str(message)) if status == "failed" else None,
            error_message=str(message) if status == "failed" and message else None,
            raw=payload,
        )

    def _query_first_available_path(self, paths: List[str]) -> Dict[str, Any]:
        last_error = None
        for path in paths:
            try:
                _, payload = http_json("GET", "{}{}".format(self.base_url, path), self.api_key)
                if _is_task_not_exist(payload) and path != paths[-1]:
                    last_error = ProviderRuntimeError("provider_error", _extract_yobox_message(payload), 404, payload)
                    continue
                return payload
            except ProviderRuntimeError as exc:
                last_error = exc
                if exc.category == "auth_error":
                    raise
                if exc.status_code not in (404, 502):
                    raise
        if last_error:
            raise last_error
        raise ProviderRuntimeError("provider_error", "yobox 查询任务失败", 502)

    def health_check(self) -> Dict[str, Any]:
        if not self.api_key:
            return {"ok": False, "category": "auth_error", "message": "API Key 未配置"}
        try:
            health_path = self.extra.get("health_path")
            if not health_path:
                query_model_prefix = self.extra.get("query_model_prefix") or "sora-2-pro"
                health_path = "/async/tasks/{}:health-check".format(query_model_prefix)
            http_json("GET", "{}{}".format(self.base_url, health_path), self.api_key, timeout=20)
            return {"ok": True, "category": None, "message": "yobox 鉴权通过"}
        except ProviderRuntimeError as exc:
            if exc.status_code == 404:
                return {
                    "ok": True,
                    "category": None,
                    "message": "yobox 鉴权通过，测试任务不存在是预期结果",
                }
            return {
                "ok": False,
                "category": exc.category,
                "message": exc.message,
            }

    def _validate_reference_counts(
        self,
        image_urls: List[str],
        video_urls: List[str],
        audio_urls: List[str],
    ) -> None:
        if len(image_urls) > self.max_reference_images:
            raise ProviderRuntimeError("content_error", "yobox multi_ref 最多支持 9 张参考图", 400)
        if len(video_urls) > self.max_reference_videos:
            raise ProviderRuntimeError("content_error", "yobox multi_ref 最多支持 3 个参考视频", 400)
        if len(audio_urls) > self.max_reference_audios:
            raise ProviderRuntimeError("content_error", "yobox multi_ref 最多支持 3 段参考音频", 400)

    def _validate_video_options(self, extra_params: Dict[str, Any]) -> None:
        ratio = extra_params.get("ratio")
        resolution = extra_params.get("resolution")
        if ratio and ratio not in self.supported_ratios:
            raise ProviderRuntimeError("content_error", "yobox 不支持该画幅比例：{}".format(ratio), 400)
        if resolution and resolution not in self.supported_resolutions:
            raise ProviderRuntimeError("content_error", "yobox 只支持 480p / 720p", 400)

    def _resolve_mode(
        self,
        requested_mode: Any,
        image_urls: List[str],
        video_urls: List[str],
        audio_urls: List[str],
    ) -> str:
        mode = str(requested_mode or "auto")
        allowed = {"auto", "text_to_video", "image_to_video", "first_last_frame", "multi_ref"}
        if mode not in allowed:
            raise ProviderRuntimeError("content_error", "yobox 模式不支持：{}".format(mode), 400)
        if mode != "auto":
            return mode
        return "multi_ref" if image_urls or video_urls or audio_urls else "text_to_video"

    def _create_model_for_mode(
        self,
        selected_model: str,
        mode: str,
        video_urls: List[str],
        audio_urls: List[str],
    ) -> str:
        if self.extra.get("keep_selected_model_for_video_refs"):
            return selected_model
        if mode == "multi_ref" and (video_urls or audio_urls):
            return "seedance-2-official2"
        return selected_model

    def _validate_image_to_video(
        self,
        image_urls: List[str],
        video_urls: List[str],
        audio_urls: List[str],
    ) -> None:
        if len(image_urls) != 1 or video_urls or audio_urls:
            raise ProviderRuntimeError("content_error", "yobox image_to_video 需要且只能传 1 张参考图", 400)

    def _validate_first_last_frame(
        self,
        image_urls: List[str],
        video_urls: List[str],
        audio_urls: List[str],
    ) -> None:
        if len(image_urls) != 2 or video_urls or audio_urls:
            raise ProviderRuntimeError("content_error", "yobox first_last_frame 需要且只能传 2 张参考图", 400)

    def _validate_multi_ref(
        self,
        image_urls: List[str],
        video_urls: List[str],
        audio_urls: List[str],
    ) -> None:
        if not (image_urls or video_urls or audio_urls):
            raise ProviderRuntimeError("content_error", "yobox multi_ref 至少需要一个参考素材", 400)

    def _prompt_with_reference_tags(
        self,
        prompt: str,
        image_urls: List[str],
        video_urls: List[str],
        audio_urls: List[str],
    ) -> str:
        tags = []
        tags.extend("@image_file_{}".format(index) for index in range(1, len(image_urls) + 1))
        tags.extend("@video_file_{}".format(index) for index in range(1, len(video_urls) + 1))
        tags.extend("@audio_file_{}".format(index) for index in range(1, len(audio_urls) + 1))
        missing_tags = [tag for tag in tags if tag not in prompt]
        if not missing_tags:
            return prompt
        return "{}\n\nReference assets: {}".format(prompt, " ".join(missing_tags))


def _map_status(status: Any) -> str:
    value = str(status or "").upper()
    mapping = {
        "PENDING": "pending",
        "SUBMITTED": "pending",
        "IN_PROGRESS": "running",
        "PROCESSING": "running",
        "RUNNING": "running",
        "COMPLETED": "succeeded",
        "SUCCESS": "succeeded",
        "SUCCEEDED": "succeeded",
        "FAILED": "failed",
        "FAIL": "failed",
        "CANCELED": "canceled",
        "CANCELLED": "canceled",
        "EXPIRED": "expired",
    }
    return mapping.get(value, "running")


def _first_result_url(payload: Dict[str, Any]) -> Any:
    results = payload.get("results")
    if not isinstance(results, list) or not results:
        return None
    first = results[0]
    if not isinstance(first, dict):
        return None
    return first.get("url")


def _is_task_not_exist(payload: Dict[str, Any]) -> bool:
    return _extract_yobox_message(payload).lower() in {"task_not_exist", "task not exist", "task not found"}


def _extract_yobox_message(payload: Dict[str, Any]) -> str:
    for key in ("message", "msg", "error", "detail"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
        if isinstance(value, dict):
            nested = value.get("message") or value.get("msg") or value.get("detail")
            if nested:
                return str(nested)
    data = payload.get("data")
    if isinstance(data, dict):
        return _extract_yobox_message(data)
    return "yobox 查询任务失败"
