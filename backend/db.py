import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


ROOT_DIR = Path(__file__).resolve().parent.parent
STORAGE_DIR = ROOT_DIR / "storage"
REFS_DIR = STORAGE_DIR / "refs"
DB_PATH = STORAGE_DIR / "app.db"
VOLCENGINE_MODELS = [
    "doubao-seedance-2-0-260128",
    "doubao-seedance-2-0-fast-260128",
]
YOBOX_MODELS = ["seedance-2-official2", "seedance-2-official2-fast"]
BYTEFOR_MODELS = ["seedance-2.0-fast", "seedance-2.0"]
YOBOX_BASE_URL = "https://api.yoboxai.com"
LEGACY_YOBOX_BASE_URLS = {
    "https://www.seedance2-pro.net/openapi/v1",
}
LEGACY_VOLCENGINE_MODELS = [
    [],
    ["doubao-seedance-2-0-pro"],
]
LEGACY_YOBOX_MODELS = [
    ["seedance-2-official2"],
]
LEGACY_BYTEFOR_MODELS = [
    [],
    ["Seedance 2.0 Fast", "Seedance 2.0 Pro"],
]


DEFAULT_PROVIDERS = [
    {
        "name": "火山引擎官方",
        "type": "volcengine",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "api_key": "",
        "enabled": 1,
        "models": VOLCENGINE_MODELS,
        "extra": {},
    },
    {
        "name": "yobox",
        "type": "yobox",
        "base_url": YOBOX_BASE_URL,
        "api_key": "",
        "enabled": 1,
        "models": YOBOX_MODELS,
        "extra": {},
    },
    {
        "name": "bytefor",
        "type": "bytefor",
        "base_url": "https://api.bytefor.com",
        "api_key": "",
        "enabled": 1,
        "models": BYTEFOR_MODELS,
        "extra": {},
    },
    {
        "name": "Mock Provider",
        "type": "mock",
        "base_url": "mock://local",
        "api_key": "",
        "enabled": 1,
        "models": ["mock-seedance-2.0"],
        "extra": {},
    },
]


def connect() -> sqlite3.Connection:
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    REFS_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(value: Optional[str], default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


def init_db() -> None:
    with connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS providers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                type TEXT NOT NULL,
                base_url TEXT NOT NULL DEFAULT '',
                api_key TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                models_json TEXT NOT NULL DEFAULT '[]',
                extra_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                path TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provider_id INTEGER REFERENCES providers(id) ON DELETE SET NULL,
                provider_task_id TEXT NOT NULL,
                model TEXT NOT NULL,
                prompt TEXT NOT NULL,
                request_json TEXT NOT NULL,
                duration INTEGER NOT NULL,
                image_refs_json TEXT NOT NULL DEFAULT '[]',
                video_refs_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL,
                progress INTEGER,
                video_url TEXT,
                last_frame_url TEXT,
                error_category TEXT,
                error_message TEXT,
                raw_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                finished_at TEXT,
                last_checked_at TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
            CREATE INDEX IF NOT EXISTS idx_tasks_created ON tasks(created_at DESC);
            """
        )
        _ensure_column(conn, "tasks", "last_frame_url", "TEXT")

        _ensure_default_providers(conn)


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    rows = conn.execute("PRAGMA table_info({})".format(table)).fetchall()
    if any(row["name"] == column for row in rows):
        return
    conn.execute("ALTER TABLE {} ADD COLUMN {} {}".format(table, column, definition))


def _ensure_default_providers(conn: sqlite3.Connection) -> None:
    existing_rows = conn.execute("SELECT id, type, base_url, models_json FROM providers").fetchall()
    existing_types = {row["type"] for row in existing_rows}
    for provider in DEFAULT_PROVIDERS:
        if provider["type"] in existing_types:
            continue
        conn.execute(
            """
            INSERT INTO providers
                (name, type, base_url, api_key, enabled, models_json, extra_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                provider["name"],
                provider["type"],
                provider["base_url"],
                provider["api_key"],
                provider["enabled"],
                dumps(provider["models"]),
                dumps(provider["extra"]),
            ),
        )

    # Keep old projects generated by earlier scaffolding aligned with confirmed Ark model IDs.
    for row in existing_rows:
        if row["type"] != "volcengine":
            if row["type"] == "yobox":
                current_models = loads(row["models_json"], [])
                if current_models in LEGACY_YOBOX_MODELS:
                    conn.execute(
                        "UPDATE providers SET models_json = ? WHERE id = ?",
                        (dumps(YOBOX_MODELS), row["id"]),
                    )
                if str(row["base_url"]).rstrip("/") in LEGACY_YOBOX_BASE_URLS:
                    conn.execute(
                        "UPDATE providers SET base_url = ? WHERE id = ?",
                        (YOBOX_BASE_URL, row["id"]),
                    )
            if row["type"] == "bytefor":
                current_models = loads(row["models_json"], [])
                if current_models in LEGACY_BYTEFOR_MODELS:
                    conn.execute(
                        "UPDATE providers SET models_json = ? WHERE id = ?",
                        (dumps(BYTEFOR_MODELS), row["id"]),
                    )
            continue
        current_models = loads(row["models_json"], [])
        if current_models in LEGACY_VOLCENGINE_MODELS:
            conn.execute(
                "UPDATE providers SET models_json = ? WHERE id = ?",
                (dumps(VOLCENGINE_MODELS), row["id"]),
            )


def mask_api_key(api_key: str) -> str:
    if not api_key:
        return ""
    if len(api_key) <= 8:
        return "*" * len(api_key)
    return "{}****{}".format(api_key[:3], api_key[-4:])


def row_to_provider(row: sqlite3.Row, include_secret: bool = False) -> Dict[str, Any]:
    provider = dict(row)
    provider["enabled"] = bool(provider["enabled"])
    provider["models"] = loads(provider.pop("models_json", "[]"), [])
    provider["extra"] = loads(provider.pop("extra_json", "{}"), {})
    api_key = provider.pop("api_key", "")
    if include_secret:
        provider["api_key"] = api_key
    provider["api_key_masked"] = mask_api_key(api_key)
    return provider


def row_to_file(row: sqlite3.Row) -> Dict[str, Any]:
    item = dict(row)
    item["url"] = "/refs/{}".format(item["stored_name"])
    return item


def row_to_task(row: sqlite3.Row) -> Dict[str, Any]:
    task = dict(row)
    task["image_refs"] = loads(task.pop("image_refs_json", "[]"), [])
    task["video_refs"] = loads(task.pop("video_refs_json", "[]"), [])
    task["request"] = loads(task.pop("request_json", "{}"), {})
    task["raw"] = loads(task.pop("raw_json", "{}"), {})
    content = task["raw"].get("content") if isinstance(task["raw"].get("content"), dict) else {}
    if not task.get("last_frame_url") and content.get("last_frame_url"):
        task["last_frame_url"] = content["last_frame_url"]
    return task


def fetch_provider(conn: sqlite3.Connection, provider_id: int, include_secret: bool = False) -> Optional[Dict[str, Any]]:
    row = conn.execute("SELECT * FROM providers WHERE id = ?", (provider_id,)).fetchone()
    if row is None:
        return None
    return row_to_provider(row, include_secret=include_secret)


def fetch_files(conn: sqlite3.Connection, file_ids: Iterable[int]) -> List[Dict[str, Any]]:
    ids = list(file_ids)
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    rows = conn.execute("SELECT * FROM files WHERE id IN ({})".format(placeholders), ids).fetchall()
    by_id = {row["id"]: row_to_file(row) for row in rows}
    return [by_id[file_id] for file_id in ids if file_id in by_id]
