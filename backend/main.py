import datetime as dt
import json
import mimetypes
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.request import Request, urlopen

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .providers.base import ProviderRuntimeError, TERMINAL_STATUSES
from .providers.registry import defaults_for, get_provider
from .schemas import GeneratePayload, ProviderPayload


FRONTEND_DIR = db.ROOT_DIR / "frontend"
FRONTEND_DIST_DIR = FRONTEND_DIR / "dist"
MAX_IMAGE_BYTES = 30 * 1024 * 1024
MAX_VIDEO_BYTES = 50 * 1024 * 1024
ALLOWED_IMAGE_MIME_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/bmp",
    "image/tiff",
    "image/gif",
}
ALLOWED_VIDEO_MIME_TYPES = {"video/mp4", "video/quicktime"}

app = FastAPI(title="Seedance Multi Provider Workflow")


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(request, exc):
    errors = jsonable_encoder(exc.errors())
    return JSONResponse(
        status_code=422,
        content={
            "detail": {
                "category": "validation_error",
                "message": "请求格式校验失败：{}".format(_format_validation_errors(errors)),
                "errors": errors,
            }
        },
    )


@app.on_event("startup")
def startup() -> None:
    db.init_db()


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"ok": True}


@app.get("/api/providers")
def list_providers() -> List[Dict[str, Any]]:
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM providers
            ORDER BY
                CASE type
                    WHEN 'volcengine' THEN 1
                    WHEN 'yobox' THEN 2
                    WHEN 'bytefor' THEN 3
                    WHEN 'mock' THEN 4
                    ELSE 5
                END,
                id
            """
        ).fetchall()
        return [_provider_response(db.row_to_provider(row, include_secret=True)) for row in rows]


@app.post("/api/providers")
def create_provider(payload: ProviderPayload) -> Dict[str, Any]:
    data = _payload_dict(payload)
    defaults = defaults_for(data["type"])
    models = data["models"] or defaults["models"]
    base_url = data["base_url"] or defaults["base_url"]
    with db.connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO providers
                (name, type, base_url, api_key, enabled, models_json, extra_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                data["name"].strip(),
                data["type"],
                base_url,
                data.get("api_key") or "",
                1 if data.get("enabled", True) else 0,
                db.dumps(models),
                db.dumps(data.get("extra") or {}),
            ),
        )
        provider = db.fetch_provider(conn, cursor.lastrowid, include_secret=True)
        return _provider_response(provider)


@app.put("/api/providers/{provider_id}")
def update_provider(provider_id: int, payload: ProviderPayload) -> Dict[str, Any]:
    data = _payload_dict(payload)
    with db.connect() as conn:
        current = db.fetch_provider(conn, provider_id, include_secret=True)
        if current is None:
            raise HTTPException(404, "供应商不存在")
        defaults = defaults_for(data["type"])
        api_key = data.get("api_key")
        if api_key is None or api_key == "":
            api_key = current.get("api_key", "")
        conn.execute(
            """
            UPDATE providers
            SET name = ?, type = ?, base_url = ?, api_key = ?, enabled = ?,
                models_json = ?, extra_json = ?
            WHERE id = ?
            """,
            (
                data["name"].strip(),
                data["type"],
                data["base_url"] or defaults["base_url"],
                api_key,
                1 if data.get("enabled", True) else 0,
                db.dumps(data["models"] or defaults["models"]),
                db.dumps(data.get("extra") or {}),
                provider_id,
            ),
        )
        provider = db.fetch_provider(conn, provider_id, include_secret=True)
        return _provider_response(provider)


@app.delete("/api/providers/{provider_id}")
def delete_provider(provider_id: int) -> Dict[str, Any]:
    with db.connect() as conn:
        current = db.fetch_provider(conn, provider_id, include_secret=True)
        if current is None:
            raise HTTPException(404, "供应商不存在")
        conn.execute("DELETE FROM providers WHERE id = ?", (provider_id,))
        return {"ok": True}


@app.post("/api/providers/{provider_id}/test")
def test_provider(provider_id: int) -> Dict[str, Any]:
    with db.connect() as conn:
        provider_config = db.fetch_provider(conn, provider_id, include_secret=True)
    if provider_config is None:
        raise HTTPException(404, "供应商不存在")
    return get_provider(provider_config).health_check()


@app.post("/api/files")
def upload_file(file: UploadFile = File(...)) -> Dict[str, Any]:
    content_type = file.content_type or mimetypes.guess_type(file.filename or "")[0] or "application/octet-stream"
    if not (content_type in ALLOWED_IMAGE_MIME_TYPES or content_type in ALLOWED_VIDEO_MIME_TYPES):
        raise HTTPException(400, "只支持 jpeg/png/webp/bmp/tiff/gif 图片，以及 mp4/mov 视频")

    suffix = Path(file.filename or "").suffix
    stored_name = "{}{}".format(uuid.uuid4().hex, suffix)
    target = db.REFS_DIR / stored_name
    data = file.file.read()
    if content_type in ALLOWED_IMAGE_MIME_TYPES and len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(400, "单张图片不能超过 30 MB")
    if content_type in ALLOWED_VIDEO_MIME_TYPES and len(data) > MAX_VIDEO_BYTES:
        raise HTTPException(400, "单个视频不能超过 50 MB")
    target.write_bytes(data)

    with db.connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO files (original_name, stored_name, path, mime_type, size)
            VALUES (?, ?, ?, ?, ?)
            """,
            (file.filename or stored_name, stored_name, str(target), content_type, len(data)),
        )
        row = conn.execute("SELECT * FROM files WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return db.row_to_file(row)


@app.post("/api/generate")
def generate(payload: GeneratePayload) -> Dict[str, Any]:
    data = _payload_dict(payload)
    prompt = data["prompt"].strip()
    if not prompt:
        raise HTTPException(400, "提示词不能为空")
    if data["duration"] < 4 or data["duration"] > 15:
        raise HTTPException(400, "时长必须在 4-15 秒之间")

    with db.connect() as conn:
        provider_config = db.fetch_provider(conn, data["provider_id"], include_secret=True)
        if provider_config is None:
            raise HTTPException(404, "供应商不存在")
        if not provider_config["enabled"]:
            raise HTTPException(400, "供应商已禁用")

        image_files = db.fetch_files(conn, data.get("image_file_ids") or [])
        video_files = db.fetch_files(conn, data.get("video_file_ids") or [])

        driver = get_provider(provider_config)
        try:
            result = driver.create_task(data, {"images": image_files, "videos": video_files})
        except ProviderRuntimeError as exc:
            raise HTTPException(
                exc.status_code,
                {
                    "category": exc.category,
                    "message": exc.message,
                    "raw": exc.raw,
                },
            )

        now = _now()
        cursor = conn.execute(
            """
            INSERT INTO tasks (
                provider_id, provider_task_id, model, prompt, request_json, duration,
                image_refs_json, video_refs_json, status, progress, video_url,
                last_frame_url, error_category, error_message, raw_json, last_checked_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                provider_config["id"],
                result.provider_task_id,
                data["model"],
                prompt,
                db.dumps(data),
                data["duration"],
                db.dumps([item["id"] for item in image_files]),
                db.dumps([item["id"] for item in video_files]),
                result.status,
                result.progress,
                result.video_url,
                result.last_frame_url,
                result.error_category,
                result.error_message,
                db.dumps(result.raw or {}),
                now,
            ),
        )
        return _get_task_response(conn, cursor.lastrowid)


@app.post("/api/generate/preview")
def preview_generate(payload: GeneratePayload) -> Dict[str, Any]:
    data = _payload_dict(payload)
    prompt = data["prompt"].strip()
    if not prompt:
        raise HTTPException(400, "提示词不能为空")
    if data["duration"] < 4 or data["duration"] > 15:
        raise HTTPException(400, "时长必须在 4-15 秒之间")

    with db.connect() as conn:
        provider_config = db.fetch_provider(conn, data["provider_id"], include_secret=True)
        if provider_config is None:
            raise HTTPException(404, "供应商不存在")
        image_files = db.fetch_files(conn, data.get("image_file_ids") or [])
        video_files = db.fetch_files(conn, data.get("video_file_ids") or [])
        driver = get_provider(provider_config)
        try:
            request_preview = driver.preview_create_task(data, {"images": image_files, "videos": video_files})
        except ProviderRuntimeError as exc:
            raise HTTPException(
                exc.status_code,
                {
                    "category": exc.category,
                    "message": exc.message,
                    "raw": exc.raw,
                },
            )
        return {
            "provider": {
                "id": provider_config["id"],
                "name": provider_config["name"],
                "type": provider_config["type"],
            },
            "request": request_preview,
        }


@app.get("/api/tasks")
def list_tasks(status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    limit = min(max(limit, 1), 100)
    with db.connect() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE status = ? ORDER BY id DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [_task_response(conn, db.row_to_task(row)) for row in rows]


@app.get("/api/tasks/{task_id}")
def get_task(task_id: int) -> Dict[str, Any]:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "任务不存在")
        task = db.row_to_task(row)
        if _should_refresh(task):
            task = _refresh_task(conn, task)
        return _task_response(conn, task)


@app.get("/api/tasks/{task_id}/download")
def download_task(task_id: int) -> StreamingResponse:
    return _download_task_asset(task_id, "video_url", "mp4", "任务暂无可下载视频")


@app.get("/api/tasks/{task_id}/last-frame/download")
def download_last_frame(task_id: int) -> StreamingResponse:
    return _download_task_asset(task_id, "last_frame_url", "png", "任务暂无可下载尾帧")


def _download_task_asset(task_id: int, url_field: str, extension: str, missing_message: str) -> StreamingResponse:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "任务不存在")
        task = db.row_to_task(row)
    if _asset_expired(task):
        raise HTTPException(410, "供应商文件 URL 已超过 24 小时，请重新生成")
    if not task.get(url_field):
        raise HTTPException(400, missing_message)

    request = Request(task[url_field], headers={"User-Agent": "seedance-workflow/0.1"})
    response = urlopen(request, timeout=60)
    media_type = response.headers.get("Content-Type") or "application/octet-stream"
    filename = "task-{}.{}".format(task_id, extension)
    headers = {"Content-Disposition": 'attachment; filename="{}"'.format(filename)}
    return StreamingResponse(response, media_type=media_type, headers=headers)


def _refresh_task(conn, task: Dict[str, Any]) -> Dict[str, Any]:
    provider_config = db.fetch_provider(conn, task["provider_id"], include_secret=True)
    if provider_config is None:
        return task
    driver = get_provider(provider_config)
    try:
        result = driver.query_task(task["provider_task_id"], task)
        status = result.status
        finished_at = _now() if status in TERMINAL_STATUSES and not task.get("finished_at") else task.get("finished_at")
        conn.execute(
            """
            UPDATE tasks
            SET status = ?, progress = ?, video_url = COALESCE(?, video_url),
                last_frame_url = COALESCE(?, last_frame_url),
                error_category = ?, error_message = ?, raw_json = ?,
                finished_at = ?, last_checked_at = ?
            WHERE id = ?
            """,
            (
                status,
                result.progress,
                result.video_url,
                result.last_frame_url,
                result.error_category,
                result.error_message,
                db.dumps(result.raw or {}),
                finished_at,
                _now(),
                task["id"],
            ),
        )
    except ProviderRuntimeError as exc:
        conn.execute(
            """
            UPDATE tasks
            SET status = 'failed', error_category = ?, error_message = ?,
                raw_json = ?, finished_at = ?, last_checked_at = ?
            WHERE id = ?
            """,
            (exc.category, exc.message, db.dumps(exc.raw), _now(), _now(), task["id"]),
        )
    return db.row_to_task(conn.execute("SELECT * FROM tasks WHERE id = ?", (task["id"],)).fetchone())


def _should_refresh(task: Dict[str, Any]) -> bool:
    if task["status"] in TERMINAL_STATUSES:
        return False
    checked = task.get("last_checked_at")
    if not checked:
        return True
    try:
        last = dt.datetime.fromisoformat(checked)
    except ValueError:
        return True
    return (dt.datetime.now() - last).total_seconds() >= 2


def _get_task_response(conn, task_id: int) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return _task_response(conn, db.row_to_task(row))


def _task_response(conn, task: Dict[str, Any]) -> Dict[str, Any]:
    provider = db.fetch_provider(conn, task["provider_id"], include_secret=False) if task.get("provider_id") else None
    task["provider_name"] = provider["name"] if provider else "已删除供应商"
    task["provider_type"] = provider["type"] if provider else ""
    task["asset_expired"] = _asset_expired(task)
    return task


def _asset_expired(task: Dict[str, Any]) -> bool:
    if not (task.get("video_url") or task.get("last_frame_url")):
        return False
    finished_at = task.get("finished_at") or task.get("created_at")
    if not finished_at:
        return False
    try:
        finished = dt.datetime.fromisoformat(str(finished_at).replace("Z", "+00:00"))
    except ValueError:
        return False
    if finished.tzinfo is not None:
        now = dt.datetime.now(finished.tzinfo)
    else:
        now = dt.datetime.now()
    return (now - finished).total_seconds() >= 24 * 60 * 60


def _provider_response(provider: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if provider is None:
        raise HTTPException(404, "供应商不存在")
    safe = dict(provider)
    db_api_key = safe.pop("api_key", "")
    driver = get_provider(provider)
    if db_api_key:
        safe["api_key_source"] = "database"
    elif driver.api_key:
        safe["api_key_masked"] = db.mask_api_key(driver.api_key)
        safe["api_key_source"] = "env"
    else:
        safe["api_key_source"] = "empty"
    safe["capabilities"] = driver.capabilities()
    return safe


def _payload_dict(payload) -> Dict[str, Any]:
    if hasattr(payload, "model_dump"):
        return payload.model_dump()
    return payload.dict()


def _now() -> str:
    return dt.datetime.now().replace(microsecond=0).isoformat()


def _format_validation_errors(errors: List[Dict[str, Any]]) -> str:
    messages = []
    for error in errors[:3]:
        location = ".".join(str(item) for item in error.get("loc", []) if item != "body")
        message = error.get("msg") or "字段不合法"
        messages.append("{} {}".format(location or "body", message))
    if len(errors) > 3:
        messages.append("另有 {} 个错误".format(len(errors) - 3))
    return "；".join(messages)


app.mount("/refs", StaticFiles(directory=str(db.REFS_DIR)), name="refs")
if FRONTEND_DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST_DIR), html=True), name="frontend")
