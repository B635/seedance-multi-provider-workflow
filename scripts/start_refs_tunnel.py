import argparse
import json
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from queue import Empty, Queue
from pathlib import Path
from typing import Dict, List, Optional
from urllib.error import URLError
from urllib.request import urlopen


ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend import db  # noqa: E402


DEFAULT_CLOUDFLARED = Path(r"C:\Program Files (x86)\cloudflared\cloudflared.exe")
TRYCLOUDFLARE_RE = re.compile(r"https://(?!api\.)[-a-zA-Z0-9]+\.trycloudflare\.com")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start refs-only file server, open a Cloudflare Quick Tunnel, and update provider public_base_url.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--timeout", type=int, default=90)
    parser.add_argument("--cloudflared", default="")
    args = parser.parse_args()

    db.init_db()
    cloudflared = find_cloudflared(args.cloudflared)
    if cloudflared is None:
        print("cloudflared not found. Install it first with winget install --id Cloudflare.cloudflared -e", file=sys.stderr)
        return 1

    refs_url = f"http://{args.host}:{args.port}"
    refs_process = None
    tunnel_process = None
    public_url = None
    provider_snapshots: List[Dict[str, Optional[str]]] = []

    try:
        if wait_for_health(f"{refs_url}/health", timeout_seconds=2):
            print(f"refs-only server already running: {refs_url}")
        else:
            refs_process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "backend.refs_server:app",
                    "--host",
                    args.host,
                    "--port",
                    str(args.port),
                    "--log-level",
                    "warning",
                    "--no-access-log",
                ],
                cwd=str(ROOT_DIR),
            )
            if not wait_for_health(f"{refs_url}/health", timeout_seconds=12):
                print("refs-only server failed to start", file=sys.stderr)
                return 1
            print(f"refs-only server started: {refs_url}")

        tunnel_process = subprocess.Popen(
            [str(cloudflared), "tunnel", "--url", refs_url, "--no-autoupdate"],
            cwd=str(ROOT_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

        public_url = wait_for_public_url(tunnel_process, timeout_seconds=args.timeout)
        if public_url is None:
            print("Cloudflare Quick Tunnel did not produce a public URL before timeout.", file=sys.stderr)
            return 1

        provider_snapshots = update_provider_public_base_urls(public_url)
        print("")
        print(f"public_base_url: {public_url}")
        print("Updated extra.public_base_url for: {}".format(", ".join(snapshot["label"] for snapshot in provider_snapshots)))
        print("Only /refs files are exposed through this tunnel.")
        print("Keep this window running while generating with local reference files. Press Ctrl+C to stop.")

        while True:
            if tunnel_process.poll() is not None:
                print("cloudflared exited; tunnel is no longer available.", file=sys.stderr)
                return tunnel_process.returncode or 1
            if refs_process is not None and refs_process.poll() is not None:
                print("refs-only server exited; tunnel target is no longer available.", file=sys.stderr)
                return refs_process.returncode or 1
            time.sleep(2)
    except KeyboardInterrupt:
        print("")
        print("Stopping refs tunnel...")
        return 0
    finally:
        if public_url:
            restore_provider_public_base_urls(provider_snapshots, public_url)
        terminate(tunnel_process)
        terminate(refs_process)


def find_cloudflared(explicit_path: str) -> Optional[Path]:
    candidates = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    found = shutil.which("cloudflared")
    if found:
        candidates.append(Path(found))
    candidates.append(DEFAULT_CLOUDFLARED)

    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def wait_for_health(url: str, timeout_seconds: int) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return True
        except URLError:
            pass
        except OSError:
            pass
        time.sleep(0.5)
    return False


def wait_for_public_url(process: subprocess.Popen, timeout_seconds: int) -> Optional[str]:
    deadline = time.time() + timeout_seconds
    assert process.stdout is not None
    lines: Queue[str] = Queue()

    def read_output() -> None:
        for output_line in process.stdout:
            lines.put(output_line)

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()

    while time.time() < deadline:
        try:
            line = lines.get(timeout=0.5)
            print(line.rstrip())
            match = TRYCLOUDFLARE_RE.search(line)
            if match:
                return match.group(0)
        except Empty:
            pass
        if process.poll() is not None:
            while not lines.empty():
                line = lines.get_nowait()
                print(line.rstrip())
                match = TRYCLOUDFLARE_RE.search(line)
                if match:
                    return match.group(0)
            return None
    return None


def update_provider_public_base_urls(public_url: str) -> List[Dict[str, Optional[str]]]:
    snapshots: List[Dict[str, Optional[str]]] = []
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, name, type, extra_json FROM providers WHERE type IN (?, ?, ?)",
            ("volcengine", "yobox", "bytefor"),
        ).fetchall()
        if not rows:
            raise RuntimeError("volcengine/yobox/bytefor providers do not exist")
        for row in rows:
            extra = db.loads(row["extra_json"], {})
            previous_public_base_url = extra.get("public_base_url")
            extra["public_base_url"] = public_url.rstrip("/")
            conn.execute(
                "UPDATE providers SET extra_json = ? WHERE id = ?",
                (json.dumps(extra, ensure_ascii=False, separators=(",", ":")), row["id"]),
            )
            snapshots.append(
                {
                    "id": str(row["id"]),
                    "label": "{}#{} {}".format(row["type"], row["id"], row["name"]),
                    "previous_public_base_url": previous_public_base_url,
                }
            )
    return snapshots


def restore_provider_public_base_urls(snapshots: List[Dict[str, Optional[str]]], public_url: str) -> None:
    if not snapshots:
        return
    with db.connect() as conn:
        restored_labels = []
        for snapshot in snapshots:
            row = conn.execute("SELECT id, extra_json FROM providers WHERE id = ?", (snapshot["id"],)).fetchone()
            if row is None:
                continue
            extra = db.loads(row["extra_json"], {})
            if extra.get("public_base_url") != public_url.rstrip("/"):
                continue
            previous_public_base_url = snapshot.get("previous_public_base_url")
            if previous_public_base_url:
                extra["public_base_url"] = previous_public_base_url
            else:
                extra.pop("public_base_url", None)
            conn.execute(
                "UPDATE providers SET extra_json = ? WHERE id = ?",
                (json.dumps(extra, ensure_ascii=False, separators=(",", ":")), row["id"]),
            )
            restored_labels.append(snapshot["label"])
        if restored_labels:
            print("Restored extra.public_base_url for: {}".format(", ".join(restored_labels)))


def terminate(process: Optional[subprocess.Popen]) -> None:
    if process is None or process.poll() is not None:
        return
    if sys.platform == "win32":
        process.send_signal(signal.CTRL_BREAK_EVENT) if getattr(process, "creationflags", 0) else process.terminate()
    else:
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
