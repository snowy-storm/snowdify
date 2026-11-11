"""HTTP client for the SnoWind REST API."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Mapping
from hashlib import sha256
from http import HTTPStatus
from typing import Any
from urllib.parse import quote

import httpx

from core.helper import ssrf_proxy
from services.data_source.entities.snowind_import import (
    SnowindAuthType,
    SnowindCredentials,
    SnowindPageNode,
    SnowindPageType,
    SnowindSpaceNode,
)

logger = logging.getLogger(__name__)

_DEFAULT_TIMEOUT = httpx.Timeout(30.0)
_PAGE_LIMIT = 100
_ROW_LIMIT = 5000
_LOGIN_MAX_ATTEMPTS = 4
_TOKEN_TTL_SECONDS = 30 * 60
_TOKEN_CACHE: dict[str, tuple[str, float]] = {}
_TOKEN_LOCK = threading.Lock()


class SnowindClientError(Exception):
    """Raised when a SnoWind API call fails."""


class SnowindAuthError(SnowindClientError):
    """Raised when SnoWind rejects credentials."""


class SnowindClient:
    def __init__(self, credentials: SnowindCredentials) -> None:
        self._credentials = credentials
        self._base_url = credentials.base_url.rstrip("/")
        self._token: str | None = None
        self._token_cache_key = _password_token_cache_key(credentials)
        if credentials.auth_type is SnowindAuthType.BEARER:
            self._token = credentials.api_key
        elif self._token_cache_key:
            self._token = _get_cached_token(self._token_cache_key)

    def authenticate(self) -> Mapping[str, Any]:
        """Validate credentials and return the current user payload."""
        if self._credentials.auth_type is SnowindAuthType.PASSWORD:
            self._login(force=True)
        return self._post("users/me")

    def list_spaces_with_pages(self) -> tuple[SnowindSpaceNode, ...]:
        self._ensure_token()
        spaces: list[SnowindSpaceNode] = []
        for space in self._paginate("spaces", body={}):
            space_id = str(space["id"])
            space_name = str(space.get("name") or "Untitled space")
            pages = self._list_space_pages(space_id)
            spaces.append(SnowindSpaceNode(space_id=space_id, space_name=space_name, pages=pages))
        return tuple(spaces)

    def get_page_markdown(self, page_id: str) -> Mapping[str, Any]:
        self._ensure_token()
        return self._post("pages/info", {"pageId": page_id, "format": "markdown"})

    def get_page_info(self, page_id: str) -> Mapping[str, Any]:
        self._ensure_token()
        return self._post("pages/info", {"pageId": page_id, "format": "json"})

    def get_base_markdown(self, page_id: str) -> str:
        self._ensure_token()
        base = self._post("bases/info", {"pageId": page_id})
        title = str(base.get("name") or "Untitled base")
        properties = [prop for prop in (base.get("properties") or []) if isinstance(prop, Mapping) and "id" in prop]
        primary_order = sorted(
            properties,
            key=lambda prop: (0 if prop.get("isPrimary") else 1, str(prop.get("position") or "")),
        )
        headers = [str(prop.get("name") or prop.get("id") or "") for prop in primary_order]
        rows, references = self._paginate_rows(page_id)
        lines = [f"# {title}", ""]
        if headers:
            lines.append("| " + " | ".join(headers) + " |")
            lines.append("| " + " | ".join("---" for _ in headers) + " |")
        for row in rows:
            cells = row.get("cells") if isinstance(row.get("cells"), Mapping) else {}
            values: list[str] = []
            for prop in primary_order:
                prop_id = str(prop["id"])
                values.append(
                    _escape_markdown_cell(
                        _format_cell(cells.get(prop_id), prop, references),
                    )
                )
            if values:
                lines.append("| " + " | ".join(values) + " |")
        return "\n".join(lines).strip() + "\n"

    def _paginate_rows(self, page_id: str) -> tuple[list[dict[str, Any]], Mapping[str, Any]]:
        items: list[dict[str, Any]] = []
        references: dict[str, Any] = {}
        cursor: str | None = None
        while True:
            payload: dict[str, Any] = {"pageId": page_id, "limit": _ROW_LIMIT}
            if cursor:
                payload["cursor"] = cursor
            data = self._post("bases/rows", payload)
            if not isinstance(data, Mapping):
                break
            page_items = data.get("items")
            if isinstance(page_items, list):
                for item in page_items:
                    if isinstance(item, Mapping):
                        items.append(dict(item))
            page_references = data.get("references")
            if isinstance(page_references, Mapping):
                for key, value in page_references.items():
                    existing = references.get(key)
                    if isinstance(existing, list) and isinstance(value, list):
                        references[key] = existing + value
                    else:
                        references[key] = value
            meta = data.get("meta")
            next_cursor = meta.get("nextCursor") if isinstance(meta, Mapping) else None
            if not next_cursor:
                break
            cursor = str(next_cursor)
        return items, references

    def download_page_file(self, page_id: str) -> tuple[str, bytes, str | None]:
        """Return (file_name, content, mime_type) for a file-type page."""
        page = self.get_page_info(page_id)
        attachment_id, file_name, mime_type = _extract_file_attachment(page)
        if not attachment_id or not file_name:
            raise SnowindClientError(f"SnoWind page {page_id} has no downloadable attachment")
        content = self.download_attachment(attachment_id, file_name)
        return file_name, content, mime_type

    def download_attachment(self, attachment_id: str, file_name: str) -> bytes:
        self._ensure_token()
        url = self._build_url(f"files/{attachment_id}/{quote(file_name)}")
        response = ssrf_proxy.get(
            url,
            headers=self._headers(json_body=False),
            timeout=_DEFAULT_TIMEOUT,
            max_retries=0,
        )
        if response.status_code != HTTPStatus.OK:
            raise SnowindClientError(
                f"Failed to download SnoWind attachment {attachment_id}: HTTP {response.status_code}"
            )
        return response.content

    def _list_space_pages(self, space_id: str) -> tuple[SnowindPageNode, ...]:
        pages: list[SnowindPageNode] = []
        queue: list[tuple[str | None, str | None]] = [(None, None)]
        while queue:
            parent_page_id, _ = queue.pop(0)
            body: dict[str, Any] = {"spaceId": space_id}
            if parent_page_id is not None:
                body["pageId"] = parent_page_id
            for item in self._paginate("pages/sidebar-pages", body=body):
                node = _map_page_node(item, space_id=space_id, parent_id=parent_page_id)
                pages.append(node)
                if node.has_children:
                    queue.append((node.page_id, node.page_name))
        return tuple(pages)

    def _login(self, *, force: bool = False) -> None:
        if not self._credentials.email:
            raise SnowindAuthError("SnoWind email is required for password auth")
        if not force and self._token_cache_key:
            cached = _get_cached_token(self._token_cache_key)
            if cached:
                self._token = cached
                return
        url = self._build_url("auth/login")
        response: httpx.Response | None = None
        for attempt in range(_LOGIN_MAX_ATTEMPTS):
            response = ssrf_proxy.post(
                url,
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                json={"email": self._credentials.email, "password": self._credentials.api_key},
                timeout=_DEFAULT_TIMEOUT,
                max_retries=0,
            )
            if response.status_code == HTTPStatus.OK:
                break
            if response.status_code == HTTPStatus.TOO_MANY_REQUESTS and attempt + 1 < _LOGIN_MAX_ATTEMPTS:
                delay = 2 ** attempt
                logger.warning("SnoWind login rate-limited; retrying in %ss", delay)
                time.sleep(delay)
                continue
            if response.status_code in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
                raise SnowindAuthError("SnoWind email or password does not match")
            raise SnowindAuthError(f"SnoWind login failed: HTTP {response.status_code}")
        assert response is not None
        token = response.cookies.get("authToken")
        if not token:
            set_cookie = response.headers.get("set-cookie") or response.headers.get("Set-Cookie") or ""
            token = _parse_cookie_value(set_cookie, "authToken")
        if not token:
            payload = _unwrap_payload(response)
            if isinstance(payload, Mapping) and payload.get("userHasMfa"):
                raise SnowindAuthError("SnoWind account requires MFA; use an API key instead")
            raise SnowindAuthError("SnoWind login did not return an auth token")
        self._token = token
        if self._token_cache_key:
            _set_cached_token(self._token_cache_key, token)

    def _ensure_token(self) -> None:
        if self._token:
            return
        if self._credentials.auth_type is SnowindAuthType.PASSWORD:
            self._login()
            return
        raise SnowindAuthError("SnoWind API key is missing")

    def _invalidate_token(self) -> None:
        self._token = None
        if self._token_cache_key:
            _clear_cached_token(self._token_cache_key)

    def _paginate(self, path: str, *, body: Mapping[str, Any], limit: int = _PAGE_LIMIT) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            payload = dict(body)
            payload["limit"] = limit
            if cursor:
                payload["cursor"] = cursor
            data = self._post(path, payload)
            page_items = data.get("items") if isinstance(data, Mapping) else None
            if not isinstance(page_items, list):
                break
            for item in page_items:
                if isinstance(item, Mapping):
                    items.append(dict(item))
            meta = data.get("meta") if isinstance(data, Mapping) else None
            next_cursor = meta.get("nextCursor") if isinstance(meta, Mapping) else None
            if not next_cursor:
                break
            cursor = str(next_cursor)
        return items

    def _post(self, path: str, body: Mapping[str, Any] | None = None) -> Any:
        self._ensure_token()
        response = ssrf_proxy.post(
            self._build_url(path),
            headers=self._headers(json_body=True),
            json=dict(body or {}),
            timeout=_DEFAULT_TIMEOUT,
            max_retries=0,
        )
        if (
            response.status_code in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}
            and self._credentials.auth_type is SnowindAuthType.PASSWORD
        ):
            self._invalidate_token()
            self._login(force=True)
            response = ssrf_proxy.post(
                self._build_url(path),
                headers=self._headers(json_body=True),
                json=dict(body or {}),
                timeout=_DEFAULT_TIMEOUT,
                max_retries=0,
            )
        if response.status_code in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
            raise SnowindAuthError(f"SnoWind rejected the request for {path}")
        if response.status_code >= HTTPStatus.BAD_REQUEST:
            raise SnowindClientError(f"SnoWind request failed for {path}: HTTP {response.status_code}")
        return _unwrap_payload(response)

    def _headers(self, *, json_body: bool) -> dict[str, str]:
        headers = {"Accept": "application/json", "Authorization": f"Bearer {self._token}"}
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    def _build_url(self, path: str) -> str:
        return f"{self._base_url}/api/{path.lstrip('/')}"


def _password_token_cache_key(credentials: SnowindCredentials) -> str | None:
    if credentials.auth_type is not SnowindAuthType.PASSWORD or not credentials.email:
        return None
    digest = sha256(f"{credentials.base_url}|{credentials.email}|{credentials.api_key}".encode()).hexdigest()
    return f"snowind:password:{digest}"


def _get_cached_token(cache_key: str) -> str | None:
    with _TOKEN_LOCK:
        entry = _TOKEN_CACHE.get(cache_key)
        if entry is None:
            return None
        token, expires_at = entry
        if expires_at <= time.monotonic():
            _TOKEN_CACHE.pop(cache_key, None)
            return None
        return token


def _set_cached_token(cache_key: str, token: str) -> None:
    with _TOKEN_LOCK:
        _TOKEN_CACHE[cache_key] = (token, time.monotonic() + _TOKEN_TTL_SECONDS)


def _clear_cached_token(cache_key: str) -> None:
    with _TOKEN_LOCK:
        _TOKEN_CACHE.pop(cache_key, None)


def _unwrap_payload(response: httpx.Response) -> Any:
    try:
        payload = response.json()
    except ValueError as error:
        raise SnowindClientError("SnoWind returned a non-JSON response") from error
    if isinstance(payload, Mapping) and "data" in payload and payload.get("success") is True:
        return payload["data"]
    return payload


def _parse_cookie_value(set_cookie: str, name: str) -> str | None:
    prefix = f"{name}="
    for part in set_cookie.split(","):
        for segment in part.split(";"):
            segment = segment.strip()
            if segment.startswith(prefix):
                return segment[len(prefix) :]
    return None


def _map_page_node(item: Mapping[str, Any], *, space_id: str, parent_id: str | None) -> SnowindPageNode:
    page_type, selectable = _classify_page(item)
    return SnowindPageNode(
        page_id=str(item["id"]),
        page_name=str(item.get("title") or "Untitled"),
        parent_id=parent_id if parent_id is not None else (str(item["parentPageId"]) if item.get("parentPageId") else None),
        space_id=space_id,
        page_type=page_type,
        has_children=bool(item.get("hasChildren")),
        updated_at=None,
        selectable=selectable,
    )


def _classify_page(item: Mapping[str, Any]) -> tuple[SnowindPageType, bool]:
    drawing_type = item.get("drawingType")
    if drawing_type:
        return SnowindPageType.PAGE, False
    file_type = item.get("fileType")
    if file_type == "pdf":
        return SnowindPageType.PDF, True
    if file_type == "word":
        return SnowindPageType.WORD, True
    if file_type == "spreadsheet":
        return SnowindPageType.SPREADSHEET, True
    if file_type == "slide":
        return SnowindPageType.PAGE, False
    if item.get("isBase"):
        return SnowindPageType.BASE, True
    return SnowindPageType.PAGE, True


def _extract_file_attachment(page: Mapping[str, Any]) -> tuple[str | None, str | None, str | None]:
    content = page.get("content")
    if not isinstance(content, Mapping):
        return None, None, None
    nodes = content.get("content")
    if not isinstance(nodes, list) or not nodes:
        return None, None, None
    node = nodes[0]
    if not isinstance(node, Mapping):
        return None, None, None
    attrs = node.get("attrs") if isinstance(node.get("attrs"), Mapping) else {}
    attachment_id = attrs.get("attachmentId")
    file_name = attrs.get("name")
    mime_type = attrs.get("mime")
    return (
        str(attachment_id) if attachment_id else None,
        str(file_name) if file_name else None,
        str(mime_type) if mime_type else None,
    )


def _format_cell(value: Any, prop: Mapping[str, Any], references: Mapping[str, Any]) -> str:
    if value is None:
        return ""
    if isinstance(value, Mapping) and value.get("__err"):
        return ""
    prop_type = str(prop.get("type") or "text")
    opts = prop.get("typeOptions") if isinstance(prop.get("typeOptions"), Mapping) else {}
    if prop_type in {"select", "status"}:
        choices = opts.get("choices") if isinstance(opts.get("choices"), list) else []
        for choice in choices:
            if isinstance(choice, Mapping) and choice.get("id") == value:
                return str(choice.get("name") or value)
        return str(value)
    if prop_type == "multiSelect":
        ids = value if isinstance(value, list) else [value]
        names: list[str] = []
        choices = opts.get("choices") if isinstance(opts.get("choices"), list) else []
        choice_map = {
            str(choice.get("id")): str(choice.get("name") or choice.get("id"))
            for choice in choices
            if isinstance(choice, Mapping) and choice.get("id")
        }
        for item in ids:
            names.append(choice_map.get(str(item), str(item)))
        return ", ".join(names)
    if prop_type == "checkbox":
        return "true" if value else "false"
    if prop_type == "person":
        users = references.get("users") if isinstance(references.get("users"), list) else []
        user_map = {
            str(user.get("id")): str(user.get("name") or user.get("id"))
            for user in users
            if isinstance(user, Mapping) and user.get("id")
        }
        ids = value if isinstance(value, list) else [value]
        return ", ".join(user_map.get(str(item), str(item)) for item in ids if item)
    if prop_type == "page":
        pages = references.get("pages") if isinstance(references.get("pages"), list) else []
        page_map = {
            str(page.get("id")): str(page.get("title") or page.get("id"))
            for page in pages
            if isinstance(page, Mapping) and page.get("id")
        }
        ids = value if isinstance(value, list) else [value]
        return ", ".join(page_map.get(str(item), str(item)) for item in ids if item)
    if prop_type == "file":
        files = value if isinstance(value, list) else []
        names = [
            str(file.get("fileName") or file.get("id"))
            for file in files
            if isinstance(file, Mapping)
        ]
        return ", ".join(names)
    if isinstance(value, list):
        return ", ".join(str(item) for item in value)
    return str(value)


def _escape_markdown_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")
