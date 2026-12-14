"""Minimal JSON-RPC client for the Civil3D MCP plugin's TCP listener.

The plugin listens on 127.0.0.1:<port>, reads one JSON object per connection
and answers with one JSON object (see Civil3D-MCP-Plugin/RpcTcpServer.cs).
The service talks to it directly only to open and save the job drawing; all
drafting goes through Claude and the MCP server.
"""

from __future__ import annotations

import json
import socket
import uuid


class Civil3DError(RuntimeError):
    pass


def call(port: int, method: str, params: dict | None = None, timeout: float = 300.0) -> object:
    request = {"jsonrpc": "2.0", "method": method, "params": params or {}, "id": uuid.uuid4().hex}
    data = json.dumps(request).encode("utf-8")
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.settimeout(timeout)
        sock.sendall(data)
        buf = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
            try:
                response = json.loads(buf.decode("utf-8"))
                break
            except ValueError:
                continue
    if not buf:
        raise Civil3DError(f"Civil 3D on port {port} closed the connection without answering {method}.")
    response = json.loads(buf.decode("utf-8"))
    if response.get("error"):
        err = response["error"]
        raise Civil3DError(f"{method}: {err.get('message')} ({(err.get('data') or {}).get('code')})")
    return response.get("result")


def is_up(port: int) -> bool:
    try:
        call(port, "getCivil3DHealth", timeout=15)
        return True
    except (OSError, Civil3DError, ValueError):
        return False


def open_job_drawing(port: int, dwg_path: str) -> dict:
    """Open the job drawing in the service Civil 3D and make it the active tab."""
    return call(port, "openDrawing", {"path": dwg_path})


def save_job_drawing(port: int, dwg_path: str) -> dict:
    call(port, "activateDocument", {"drawing": dwg_path})
    return call(port, "saveDrawing", {})


def close_other_drawings(port: int, keep: str) -> list[str]:
    """Close earlier job drawings (already saved) so they do not pile up.

    AutoCAD cannot close the active tab, so this runs after the next job's
    drawing is open and active. Unsaved tabs such as Drawing1 are left alone.
    """
    closed = []
    listing = call(port, "listDocuments") or {}
    for doc in listing.get("documents", []):
        path = doc.get("filePath") or ""
        if doc.get("isActive") or not path.lower().endswith(".dwg"):
            continue
        if path.replace("/", "\\").lower() == keep.replace("/", "\\").lower():
            continue
        if "\\input\\" not in path.replace("/", "\\").lower():
            continue  # only drawings the service opened from UDS\Input
        try:
            call(port, "closeDrawing", {"drawing": path, "save": False})
            closed.append(path)
        except Civil3DError:
            pass
    return closed
