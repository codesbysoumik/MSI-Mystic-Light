"""Authenticated loopback-only daemon control channel."""

from __future__ import annotations

import json
import os
import secrets
import socket
import threading
from pathlib import Path
from typing import Any, Callable


def _atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    temporary.replace(path)


class TokenStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def get(self) -> str:
        if self.path.exists():
            token = self.path.read_text(encoding="utf-8").strip()
            if token:
                return token
        token = secrets.token_urlsafe(32)
        _atomic_text(self.path, token + "\n")
        return token


class ControlServer:
    def __init__(self, token_path: Path, endpoint_path: Path, dispatch: Callable[[str, dict], Any]):
        self.token_store = TokenStore(token_path)
        self.endpoint_path = Path(endpoint_path)
        self.dispatch = dispatch
        self.token = self.token_store.get()
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.port: int | None = None

    @staticmethod
    def allowed_peer(address: str) -> bool:
        return address == "127.0.0.1"

    def start(self) -> None:
        if self._thread is not None:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(8)
        sock.settimeout(0.5)
        self._socket = sock
        self.port = sock.getsockname()[1]
        _atomic_text(self.endpoint_path, json.dumps({"host": "127.0.0.1", "port": self.port}) + "\n")
        self._stop.clear()
        self._thread = threading.Thread(target=self._serve, name="mystic-control", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                client, address = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if not self.allowed_peer(address[0]):
                client.close()
                continue
            threading.Thread(target=self._handle, args=(client,), name="mystic-control-client", daemon=True).start()

    def _handle(self, client: socket.socket) -> None:
        with client:
            client.settimeout(5)
            try:
                data = b""
                while b"\n" not in data and len(data) <= 65536:
                    chunk = client.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                request = json.loads(data.split(b"\n", 1)[0].decode("utf-8"))
                supplied = str(request.get("token", ""))
                if not secrets.compare_digest(supplied, self.token):
                    raise PermissionError("invalid control token")
                command = request.get("command")
                if not isinstance(command, str):
                    raise ValueError("command is required")
                args = request.get("args", {})
                if not isinstance(args, dict):
                    raise ValueError("args must be an object")
                result = self.dispatch(command, args)
                response = {"ok": True, "result": result}
            except Exception as exc:  # errors are returned to the local caller, never logged with key data
                response = {"ok": False, "error": str(exc)}
            client.sendall((json.dumps(response, separators=(",", ":")) + "\n").encode("utf-8"))

    def stop(self) -> None:
        self._stop.set()
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._thread = None
        try:
            self.endpoint_path.unlink()
        except FileNotFoundError:
            pass


class ControlClient:
    def __init__(self, token_path: Path, endpoint_path: Path):
        self.token_path = Path(token_path)
        self.endpoint_path = Path(endpoint_path)

    def request(self, command: str, args: dict | None = None, *, token: str | None = None) -> Any:
        endpoint = json.loads(self.endpoint_path.read_text(encoding="utf-8"))
        if endpoint.get("host") != "127.0.0.1":
            raise ConnectionError("control endpoint is not loopback")
        port = int(endpoint["port"])
        if not 1 <= port <= 65535:
            raise ConnectionError("invalid control port")
        supplied = token if token is not None else self.token_path.read_text(encoding="utf-8").strip()
        request = {"token": supplied, "command": command, "args": args or {}}
        with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
            client.sendall((json.dumps(request, separators=(",", ":")) + "\n").encode("utf-8"))
            data = b""
            while b"\n" not in data and len(data) <= 65536:
                chunk = client.recv(4096)
                if not chunk:
                    break
                data += chunk
        response = json.loads(data.split(b"\n", 1)[0].decode("utf-8"))
        if not response.get("ok"):
            raise RuntimeError(response.get("error", "control request failed"))
        return response.get("result")
