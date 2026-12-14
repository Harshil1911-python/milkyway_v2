"""Milkyway API client."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional
import json

try:
    import httpx
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore


class MilkywayError(Exception):
    """Raised when the Milkyway API returns an error."""

    def __init__(self, message: str, status_code: int | None = None, body: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


@dataclass
class Memory:
    """A single memory record."""

    id: int | None = None
    memory_id: str | None = None
    title: str = ""
    content: str = ""
    source_ai: str = "API"
    project: str = "General"
    namespace: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    raw: dict = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, d: dict) -> "Memory":
        return cls(
            id=d.get("id"),
            memory_id=d.get("memory_id"),
            title=d.get("title") or d.get("name") or "",
            content=d.get("content") or "",
            source_ai=d.get("source_ai") or "API",
            project=d.get("project") or "General",
            namespace=d.get("namespace"),
            created_at=d.get("created_at"),
            updated_at=d.get("updated_at"),
            raw=d,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "memory_id": self.memory_id,
            "title": self.title,
            "content": self.content,
            "source_ai": self.source_ai,
            "project": self.project,
            "namespace": self.namespace,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class MilkywayClient:
    """
    HTTP client for Milkyway memory API.

    Parameters
    ----------
    base_url:
        Root URL of your deployed Milkyway instance, e.g.
        ``https://milkyway.onrender.com`` (no trailing slash).
    api_key / token:
        Optional bearer token for authenticated endpoints (future use).
    timeout:
        Request timeout in seconds.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        token: str | None = None,
        timeout: float = 30.0,
    ):
        if httpx is None:
            raise ImportError(
                "httpx is required for milkyway_sdk. Install with: pip install httpx"
            )
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._headers: dict[str, str] = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        tok = token or api_key
        if tok:
            self._headers["Authorization"] = f"Bearer {tok}"

    def _url(self, path: str) -> str:
        if not path.startswith("/"):
            path = "/" + path
        return self.base_url + path

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict | None = None,
        params: dict | None = None,
    ) -> Any:
        with httpx.Client(timeout=self.timeout, headers=self._headers) as client:
            resp = client.request(
                method,
                self._url(path),
                json=json_body,
                params=params,
            )
        try:
            data = resp.json()
        except Exception:
            data = {"raw": resp.text}
        if resp.status_code >= 400:
            msg = data.get("error") if isinstance(data, dict) else str(data)
            raise MilkywayError(
                msg or f"HTTP {resp.status_code}",
                status_code=resp.status_code,
                body=data,
            )
        return data

    # ----- Memories -----

    def list_memories(self, limit: int = 50) -> list[Memory]:
        """List recent memories (newest first)."""
        data = self._request("GET", "/api/memories", params={"limit": limit})
        items = data.get("memories") or data.get("items") or []
        return [Memory.from_dict(m) for m in items]

    def add_memory(
        self,
        name: str,
        content: str = "",
        memory_id: str | None = None,
        source_ai: str = "API",
        project: str = "General",
        **extra: Any,
    ) -> Memory:
        """
        Create a memory.

        ``name`` is the human title. ``memory_id`` is an optional stable ID
        (must not equal ``name``). If omitted, the server may assign one.
        """
        if memory_id and name.strip().lower() == memory_id.strip().lower():
            raise ValueError("memory name and memory_id cannot be the same")
        body = {
            "title": name,
            "content": content,
            "source_ai": source_ai,
            "project": project,
            **extra,
        }
        if memory_id:
            body["memory_id"] = memory_id
        data = self._request("POST", "/api/memories", json_body=body)
        # API currently returns {ok, id, title}
        return Memory(
            id=data.get("id"),
            memory_id=data.get("memory_id") or memory_id,
            title=data.get("title") or name,
            content=content,
            source_ai=source_ai,
            project=project,
            raw=data,
        )

    def get_memory(self, memory_id: str | int) -> Optional[Memory]:
        """Fetch one memory by numeric id or string memory_id (best-effort via list)."""
        # Current API has no single-get; filter client-side
        for m in self.list_memories(limit=100):
            if str(m.id) == str(memory_id) or (
                m.memory_id and m.memory_id == str(memory_id)
            ):
                return m
        return None

    def health(self) -> dict:
        """Simple reachability check against the memories list endpoint."""
        try:
            data = self._request("GET", "/api/memories", params={"limit": 1})
            return {"ok": True, "count": data.get("count", 0)}
        except MilkywayError as e:
            return {"ok": False, "error": str(e), "status_code": e.status_code}
