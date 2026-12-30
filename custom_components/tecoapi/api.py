"""Async HTTP client for Tecomat Foxtrot / TC700 TecoApi (TXV 005 37 compliant).

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import math
import os
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import quote, urlsplit

import aiohttp

try:
    from yarl import URL as _YarlURL
except ImportError:
    _YarlURL = None  # type: ignore[assignment, misc]

from .const import (
    API_TYPE_MANIFEST,
    AUTH_TYPE_BASIC,
    AUTH_TYPE_DIGEST,
    DEFAULT_AUTH_TYPE,
    DEFAULT_MANIFEST_PATH,
    DEFAULT_MAX_QUERY_LENGTH,
    DEFAULT_MAX_VARS_PER_BATCH,
    DEFAULT_TIMEOUT,
    ENDPOINT_GET_INFO,
    ENDPOINT_GET_LIST,
    ENDPOINT_GET_OBJECT,
    ENDPOINT_PUT_OBJECT,
    ENDPOINT_SET_OBJECT,
    TECO_ERR_NAME_TOO_LONG,
    TECO_ERR_NO_VAR_FOUND,
    TECO_ERR_PUB_TOO_BIG,
    TECO_ERR_TOO_MANY_VARS,
    TECO_ERR_TOO_MANY_VARS_REQ,
    TECO_ERR_UNKNOWN_PARAM,
    TECO_ERR_UNSUPPORTED_AUTH,
    TECO_ERR_VAR_NOT_FOUND,
)

_LOGGER = logging.getLogger(__name__)

_ARRAY_PART_RE = re.compile(r"^(?P<name>[^\[]+)(?P<indices>(?:\[\d+(?:,\d+)*\])+)$")
_INDEX_GROUP_RE = re.compile(r"\[(\d+(?:,\d+)*)\]")
_DIGEST_PAIR_RE = re.compile(r'(\w+)=(?:"([^"]*)"|([^\s,]*))')
_MAX_VARS_LIMIT_RE = re.compile(r"(?:maximum is|allowed:)\s*(\d+)", re.IGNORECASE)
_MAX_MANIFEST_PAGES = 256  # ~983 KB ceiling (well above Tecomat's 128 KB TecoApi.pub limit)
_MAX_TRACKED_PATHS = 4096


def _encode_get_path(path: str) -> str:
    """Percent-encode a TecoApi object path while preserving literal brackets and commas."""
    return quote(path, safe="._[],")


def _make_wire_url(url: str) -> Any:
    """Wrap a pre-encoded URL in yarl.URL(encoded=True) so aiohttp never re-encodes brackets."""
    if _YarlURL is not None:
        return _YarlURL(url, encoded=True)
    return url


def _wire_request_target(wire_url: Any) -> str:
    """Return the exact on-wire request-target (path + query) used for HTTP & Digest HA2."""
    if _YarlURL is not None and isinstance(wire_url, _YarlURL):
        return wire_url.raw_path_qs
    parsed = urlsplit(str(wire_url))
    return parsed.path + (f"?{parsed.query}" if parsed.query else "")


def _decode_response_bytes(raw: bytes) -> str:
    """Decode PLC HTTP response bytes tolerantly (UTF-8 -> CP-1250 -> replacement)."""
    if not raw:
        return ""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp1250")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def _is_teco_error_dict(val: Any) -> bool:
    """Return True only for structured TecoApi error objects (not a PLC var named 'error')."""
    return isinstance(val, Mapping) and ("code" in val or "message" in val)


class TecoApiError(Exception):
    """Base exception for TecoApi client errors."""


class TecoApiConnectionError(TecoApiError):
    """Raised when the PLC cannot be reached or times out."""


class TecoApiAuthError(TecoApiError):
    """Raised on HTTP 401/403 authentication failure."""


class TecoApiTooManyVarsError(TecoApiError):
    """Raised when a GetObject batch exceeds the PLC variable or query length limit."""

    def __init__(self, message: str, *, max_vars: int | None = None) -> None:
        """Initialize with optional PLC-reported variable cap from 413.002/413.004."""
        super().__init__(message)
        self.max_vars = max_vars


class TecoApiObjectNotFoundError(TecoApiError):
    """Raised when a requested PLC object path does not exist."""


class TecoApiPubTooBigError(TecoApiError):
    """Raised when PLC reports 500.011 (TecoApi.pub exceeded Tecomat's 128 KB hard cap)."""


class TecoApiManifestError(TecoApiError):
    """Raised when an fb_HAManifest block exists on the PLC but failed to read TecoApi.pub."""

    def __init__(self, message: str, *, last_err: int | None = None) -> None:
        """Initialize with optional FileLib error code."""
        super().__init__(message)
        self.last_err = last_err


def normalize_resource_url(resource: str) -> str:
    """Normalize and validate a host or HTTP(S) URL into a TecoApi base URL ending with '/TecoApi/'."""
    url = resource.strip()
    if not url:
        raise ValueError("Resource URL or host must not be empty")

    if "://" not in url:
        url = f"http://{url}"

    parsed = urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme '{parsed.scheme}'; only http and https are allowed")
    if not parsed.hostname:
        raise ValueError("Resource URL must include a valid host or IP address")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Do not embed credentials in the URL; use the Username/Password fields")

    netloc = parsed.hostname
    if ":" in netloc and not netloc.startswith("["):
        netloc = f"[{netloc}]"
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"

    path = parsed.path.rstrip("/")
    if not path.lower().endswith("/tecoapi"):
        path = f"{path}/TecoApi"

    return f"{parsed.scheme.lower()}://{netloc}{path}/"


def deep_merge(target: dict[str, Any], source: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge source mapping into target dictionary."""
    for key, value in source.items():
        if (
            key in target
            and isinstance(target[key], dict)
            and isinstance(value, Mapping)
        ):
            deep_merge(target[key], value)
        else:
            target[key] = value
    return target


def extract_path(tree: Mapping[str, Any], path: str) -> Any:
    """Extract a dotted (and optional 1D..4D array-indexed) path from a TecoApi JSON tree.

    Supports both nested-bracket notation (`Main.arr2[0][1]`) and Mosaic comma
    notation (`Main.arr2[0,1]`).
    """
    current: Any = tree
    for part in path.split("."):
        if current is None:
            return None

        match = _ARRAY_PART_RE.match(part)
        if match:
            key = match.group("name")
            if not isinstance(current, Mapping) or key not in current:
                return None
            current = current[key]
            for grp in _INDEX_GROUP_RE.findall(match.group("indices")):
                for idx_str in grp.split(","):
                    idx = int(idx_str)
                    if not isinstance(current, list) or not (0 <= idx < len(current)):
                        return None
                    current = current[idx]
        else:
            if not isinstance(current, Mapping) or part not in current:
                return None
            current = current[part]

    return current


def count_leaf_values(obj: Any) -> int:
    """Count primitive leaf values in a nested TecoApi JSON object."""
    if isinstance(obj, Mapping):
        return sum(count_leaf_values(v) for v in obj.values())
    if isinstance(obj, list):
        return sum(count_leaf_values(v) for v in obj)
    return 1


def build_nested_put_payload(values: Mapping[str, Any]) -> dict[str, Any]:
    """Convert dotted struct paths into nested JSON objects to respect TXV 005 37's 64-char key limit."""
    root: dict[str, Any] = {}
    for path, val in values.items():
        parts = path.split(".")
        cursor = root
        for part in parts[:-1]:
            nxt = cursor.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                cursor[part] = nxt
            cursor = nxt
        cursor[parts[-1]] = val
    return root


def _validate_teco_string(val: str) -> str:
    """Validate a string value for TXV 005 37 (ASCII-only, max 255 characters)."""
    try:
        val.encode("ascii")
    except UnicodeEncodeError as err:
        raise ValueError(
            "TecoApi string values must contain ASCII characters only (TXV 005 37)"
        ) from err
    if len(val) > 255:
        raise ValueError(
            f"TecoApi string value exceeds 255-character limit (got {len(val)})"
        )
    return val


def _format_teco_scalar(val: Any) -> str:
    """Serialize a scalar JSON value without scientific notation (TXV 005 37 p. 17)."""
    if val is None:
        raise ValueError("Cannot write null/None value to TecoApi")
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if not math.isfinite(val):
            raise ValueError(f"Non-finite float value cannot be sent to TecoApi: {val}")
        # Fixed-point decimal preserving full precision without scientific notation (e.g. 1e-07 -> 0.0000001)
        txt = format(Decimal(repr(val)), "f")
        if "." in txt:
            txt = txt.rstrip("0").rstrip(".")
        return txt if txt != "-0" else "0"
    if isinstance(val, str):
        return json.dumps(_validate_teco_string(val), ensure_ascii=True)
    raise ValueError(f"Unsupported TecoApi value type: {type(val).__name__}")


def _format_set_object_value(val: Any) -> str:
    """Format a scalar value for GET SetObject?path=val (TXV 005 37 p. 31: unquoted strings)."""
    if isinstance(val, str):
        return _validate_teco_string(val)
    return _format_teco_scalar(val)


def _normalize_set_object_path(path: str) -> str:
    """Normalize nested bracket array indices (arr[0][1]) to TecoApi comma syntax (arr[0,1])."""
    parts: list[str] = []
    for part in path.split("."):
        match = _ARRAY_PART_RE.match(part)
        if match:
            flat_indices: list[str] = []
            for grp in _INDEX_GROUP_RE.findall(match.group("indices")):
                flat_indices.extend(grp.split(","))
            parts.append(f"{match.group('name')}[{','.join(flat_indices)}]")
        else:
            parts.append(part)
    return ".".join(parts)


def dumps_teco_json(obj: Any) -> bytes:
    """Serialize a PutObject payload matching TXV 005 37 parser constraints."""
    if isinstance(obj, Mapping):
        items = [
            f"{json.dumps(str(k), ensure_ascii=True)}:{dumps_teco_json(v).decode('ascii')}"
            for k, v in obj.items()
        ]
        return ("{" + ",".join(items) + "}").encode("ascii")
    if isinstance(obj, list):
        items = [dumps_teco_json(v).decode("ascii") for v in obj]
        return ("[" + ",".join(items) + "]").encode("ascii")
    return _format_teco_scalar(obj).encode("ascii")


def plan_batches(
    object_paths: Sequence[str],
    var_counts: Mapping[str, int] | None = None,
    *,
    max_vars: int = DEFAULT_MAX_VARS_PER_BATCH,
    max_query_length: int = DEFAULT_MAX_QUERY_LENGTH,
    default_var_estimate: int = 20,
) -> list[list[str]]:
    """Pack object paths into GetObject batches honoring TXV 005 37 variable & 256-char query limits."""
    batches: list[list[str]] = []
    current_batch: list[str] = []
    current_vars = 0
    current_query_len = 0

    for path in object_paths:
        est_vars = max(1, (var_counts or {}).get(path, default_var_estimate))
        path_len = len(_encode_get_path(path))
        added_len = path_len + (1 if current_batch else 0)

        would_exceed_vars = current_batch and (current_vars + est_vars > max_vars)
        would_exceed_query = current_batch and (
            current_query_len + added_len > max_query_length
        )

        if would_exceed_vars or would_exceed_query:
            batches.append(current_batch)
            current_batch = [path]
            current_vars = est_vars
            current_query_len = path_len
        else:
            current_batch.append(path)
            current_vars += est_vars
            current_query_len += added_len

    if current_batch:
        batches.append(current_batch)

    return batches


def _parse_digest_challenge(header: str) -> dict[str, str]:
    """Parse a WWW-Authenticate: Digest ... header into key/value pairs."""
    if not header or not header.lower().startswith("digest "):
        return {}
    params: dict[str, str] = {}
    for match in _DIGEST_PAIR_RE.finditer(header[7:]):
        key = match.group(1).lower()
        val = match.group(2) if match.group(2) is not None else match.group(3)
        params[key] = val
    return params


def _md5_hex(data: str) -> str:
    return hashlib.md5(data.encode("utf-8")).hexdigest()


def _quote_digest(val: str) -> str:
    """Escape a value for safe inclusion in an RFC 2617 Digest quoted-string parameter."""
    if "\r" in val or "\n" in val:
        raise TecoApiAuthError("Invalid control characters in Digest authentication parameter")
    return val.replace("\\", "\\\\").replace('"', '\\"')


def _build_digest_header(
    username: str,
    password: str,
    method: str,
    url: Any,
    challenge: Mapping[str, str],
    nc: int,
    body: bytes = b"",
) -> str:
    """Build an RFC 2617 Digest Authorization header matching the exact on-wire request-target."""
    uri = _wire_request_target(url)
    realm = challenge.get("realm", "TecoApi")
    nonce = challenge.get("nonce", "")
    opaque = challenge.get("opaque")
    qop_opts = [q.strip().lower() for q in challenge.get("qop", "").split(",") if q.strip()]
    if "auth" in qop_opts:
        qop = "auth"
    elif "auth-int" in qop_opts:
        qop = "auth-int"
    else:
        qop = ""

    ha1 = _md5_hex(f"{username}:{realm}:{password}")
    if qop == "auth-int":
        body_hash = hashlib.md5(body).hexdigest()
        ha2 = _md5_hex(f"{method.upper()}:{uri}:{body_hash}")
    else:
        ha2 = _md5_hex(f"{method.upper()}:{uri}")

    q_user = _quote_digest(username)
    q_realm = _quote_digest(realm)
    q_nonce = _quote_digest(nonce)
    q_uri = _quote_digest(uri)

    if qop:
        cnonce = os.urandom(8).hex()
        nc_hex = f"{nc:08x}"
        response = _md5_hex(f"{ha1}:{nonce}:{nc_hex}:{cnonce}:{qop}:{ha2}")
        parts = [
            f'username="{q_user}"',
            f'realm="{q_realm}"',
            f'nonce="{q_nonce}"',
            f'uri="{q_uri}"',
            f"qop={qop}",
            f"nc={nc_hex}",
            f'cnonce="{cnonce}"',
            f'response="{response}"',
        ]
    else:
        response = _md5_hex(f"{ha1}:{nonce}:{ha2}")
        parts = [
            f'username="{q_user}"',
            f'realm="{q_realm}"',
            f'nonce="{q_nonce}"',
            f'uri="{q_uri}"',
            f'response="{response}"',
        ]

    if opaque:
        parts.append(f'opaque="{_quote_digest(opaque)}"')
    return "Digest " + ", ".join(parts)


@dataclass(slots=True)
class ClientMetrics:
    """Runtime telemetry for diagnostics."""

    total_get_requests: int = 0
    total_put_requests: int = 0
    total_errors: int = 0
    total_batch_splits: int = 0
    last_batch_count: int = 0
    last_poll_ms: float = 0.0
    last_put_ms: float = 0.0


class TecoApiClient:
    """High-performance async TecoApi client with Basic/Digest auth, write priority, and auto-splitting."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        resource: str,
        username: str | None = None,
        password: str | None = None,
        *,
        auth_type: str = DEFAULT_AUTH_TYPE,
        timeout: float = DEFAULT_TIMEOUT,
        max_vars_per_batch: int = DEFAULT_MAX_VARS_PER_BATCH,
        max_query_length: int = DEFAULT_MAX_QUERY_LENGTH,
    ) -> None:
        """Initialize the TecoApi HTTP client."""
        self._session = session
        self.resource = normalize_resource_url(resource)
        self._username = username or ""
        self._password = password or ""
        self._auth_type = auth_type if auth_type in (AUTH_TYPE_BASIC, AUTH_TYPE_DIGEST) else AUTH_TYPE_BASIC
        self._basic_auth_header: str | None = (
            "Basic "
            + base64.b64encode(f"{self._username}:{self._password}".encode()).decode("ascii")
            if (self._username and self._auth_type == AUTH_TYPE_BASIC)
            else None
        )
        self._digest_challenge: dict[str, str] = {}
        self._digest_nc: int = 0

        self._timeout = timeout
        self._max_vars_per_batch = max(1, min(max_vars_per_batch, 512))
        self._max_query_length = max(64, min(max_query_length, 256))

        # Serialize requests to respect Foxtrot's embedded web server,
        # while allowing write commands to preempt between read batches.
        self._request_lock = asyncio.Lock()
        self._manifest_lock = asyncio.Lock()
        self._pending_writes = 0
        self._no_pending_writes = asyncio.Event()
        self._no_pending_writes.set()

        self._learned_var_counts: dict[str, int] = {}
        self._root_leaves: dict[str, list[str]] = {}
        self._leaf_fetch_roots: set[str] = set()
        # Missing/oversized object quarantine: path -> next retry monotonic timestamp
        self._quarantined_objects: dict[str, float] = {}
        self._quarantine_ttl: float = 300.0
        self.metrics = ClientMetrics()

    @property
    def learned_var_counts(self) -> dict[str, int]:
        """Return observed leaf variable counts per queried object path."""
        return dict(self._learned_var_counts)

    def seed_var_counts(self, var_counts: Mapping[str, int]) -> None:
        """Pre-populate leaf variable counts (e.g. from TecoApi.pub)."""
        for path, count in var_counts.items():
            if count > 0:
                self._record_var_count(path, count)

    def seed_root_leaves(self, root_leaves: Mapping[str, Sequence[str]]) -> None:
        """Register known leaf paths per root so oversized structs can be fetched by leaves."""
        for root, leaves in root_leaves.items():
            clean = list(dict.fromkeys(leaves))
            if clean:
                self._root_leaves[root] = clean

    def _record_var_count(self, path: str, count: int) -> None:
        if path not in self._learned_var_counts and len(self._learned_var_counts) >= _MAX_TRACKED_PATHS:
            oldest = next(iter(self._learned_var_counts))
            self._learned_var_counts.pop(oldest, None)
        self._learned_var_counts[path] = count

    def _quarantine_path(self, path: str) -> bool:
        """Quarantine a path and return True if this is the first time seeing it quarantined."""
        first_seen = path not in self._quarantined_objects
        if first_seen and len(self._quarantined_objects) >= _MAX_TRACKED_PATHS:
            oldest = next(iter(self._quarantined_objects))
            self._quarantined_objects.pop(oldest, None)
        self._quarantined_objects[path] = time.monotonic() + self._quarantine_ttl
        return first_seen

    def _build_request_headers(
        self,
        method: str,
        wire_url: Any,
        base_headers: dict[str, str] | None = None,
        body: bytes = b"",
    ) -> dict[str, str]:
        headers = dict(base_headers or {})
        headers.setdefault("Accept", "application/json")
        if self._auth_type == AUTH_TYPE_DIGEST and self._username and self._digest_challenge:
            self._digest_nc += 1
            headers["Authorization"] = _build_digest_header(
                self._username,
                self._password,
                method,
                wire_url,
                self._digest_challenge,
                self._digest_nc,
                body=body,
            )
            return headers
        if self._basic_auth_header:
            headers["Authorization"] = self._basic_auth_header
        return headers

    async def _send_with_auth(
        self,
        method: str,
        url: str,
        *,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, str]:
        """Execute GET or PUT with exact wire URL signing, Digest retry, and tolerant decoding."""
        wire_url = _make_wire_url(url)
        for attempt in range(2):
            req_headers = self._build_request_headers(
                method, wire_url, headers, body=data or b""
            )
            req_coro = (
                self._session.get(wire_url, headers=req_headers)
                if method == "GET"
                else self._session.put(wire_url, headers=req_headers, data=data)
            )
            async with asyncio.timeout(self._timeout), req_coro as resp:
                status = resp.status
                www_auth = resp.headers.get("WWW-Authenticate", "") if hasattr(resp, "headers") else ""
                if hasattr(resp, "read"):
                    raw = await resp.read()
                    text = _decode_response_bytes(raw)
                else:
                    text = await resp.text()

                # Handle Digest challenge (initial 401.023 or stale nonce 401.020)
                if (
                    status == 401
                    and attempt == 0
                    and self._username
                    and www_auth.lower().startswith("digest ")
                    and (
                        self._auth_type == AUTH_TYPE_DIGEST
                        or not self._basic_auth_header
                    )
                ):
                    challenge = _parse_digest_challenge(www_auth)
                    if challenge.get("nonce"):
                        self._digest_challenge = challenge
                        self._digest_nc = 0
                        continue

                return status, text

        return 401, ""

    async def _request_get_json(self, url: str, *, allow_empty: bool = False) -> Any:
        """Execute a GET request with proper connection release and error classification."""
        while self._pending_writes > 0:
            await self._no_pending_writes.wait()

        async with self._request_lock:
            self.metrics.total_get_requests += 1
            try:
                status, text = await self._send_with_auth("GET", url)
            except (TimeoutError, aiohttp.ClientError) as err:
                self.metrics.total_errors += 1
                raise TecoApiConnectionError(
                    f"Failed to communicate with PLC at {url}: {err}"
                ) from err

            if status in (401, 403):
                self.metrics.total_errors += 1
                raise TecoApiAuthError(
                    f"Authentication failed (HTTP {status}) for {url}"
                )

            if status in (413, 414):
                self.metrics.total_errors += 1
                self._check_teco_error_payload(text, status)
                raise TecoApiTooManyVarsError(
                    f"Batch rejected by PLC (HTTP {status})"
                )

            if status != 200:
                self.metrics.total_errors += 1
                self._check_teco_error_payload(text, status)
                raise TecoApiError(
                    f"Unexpected HTTP {status} for {url}: {text[:200]}"
                )

            if not text or not text.strip():
                if allow_empty:
                    return None
                self.metrics.total_errors += 1
                raise TecoApiError(f"Empty HTTP 200 response from PLC ({url})")

            try:
                payload = json.loads(text, parse_constant=lambda _: None)
            except json.JSONDecodeError as err:
                self.metrics.total_errors += 1
                raise TecoApiError(
                    f"Invalid JSON from PLC ({url}): {err}"
                ) from err

            if isinstance(payload, dict) and _is_teco_error_dict(payload.get("error")):
                self._raise_for_teco_error(payload["error"])

            return payload

    def _check_teco_error_payload(self, text: str, status: int) -> None:
        """Inspect HTTP body for a structured TecoApi error object."""
        try:
            payload = json.loads(text, parse_constant=lambda _: None)
        except json.JSONDecodeError:
            return
        if isinstance(payload, dict) and _is_teco_error_dict(payload.get("error")):
            self._raise_for_teco_error(payload["error"])

    def _raise_for_teco_error(self, error_obj: Any) -> None:
        """Convert a TecoApi JSON error object into a typed exception."""
        if isinstance(error_obj, Mapping):
            code = str(error_obj.get("code", ""))
            message = str(error_obj.get("message", error_obj))
            lower_msg = message.lower()
            if code == TECO_ERR_UNSUPPORTED_AUTH or code.startswith("401."):
                raise TecoApiAuthError(f"TecoApi {code}: {message}")
            if (
                code == TECO_ERR_PUB_TOO_BIG
                or "public file is too big" in lower_msg
            ):
                raise TecoApiPubTooBigError(f"TecoApi {code}: {message}")
            if (
                code in (TECO_ERR_TOO_MANY_VARS, TECO_ERR_TOO_MANY_VARS_REQ, TECO_ERR_NAME_TOO_LONG)
                or "too many variables" in lower_msg
            ):
                reported_limit: int | None = None
                if code in (TECO_ERR_TOO_MANY_VARS, TECO_ERR_TOO_MANY_VARS_REQ) or (
                    "too many variables" in lower_msg
                ):
                    limit_match = _MAX_VARS_LIMIT_RE.search(message)
                    if limit_match:
                        reported_limit = int(limit_match.group(1))
                raise TecoApiTooManyVarsError(
                    f"TecoApi {code}: {message}", max_vars=reported_limit
                )
            if (
                code in (TECO_ERR_VAR_NOT_FOUND, TECO_ERR_NO_VAR_FOUND, TECO_ERR_UNKNOWN_PARAM)
                or code.startswith("404.")
                or "not found" in lower_msg
                or "unknown object" in lower_msg
            ):
                raise TecoApiObjectNotFoundError(f"TecoApi {code}: {message}")
            raise TecoApiError(f"TecoApi {code}: {message}")
        raise TecoApiError(f"TecoApi error: {error_obj}")

    async def async_get_info(self) -> dict[str, Any]:
        """Fetch PLC system metadata from GetInfo."""
        url = f"{self.resource}{ENDPOINT_GET_INFO}"
        payload = await self._request_get_json(url)
        if not isinstance(payload, dict):
            raise TecoApiError("GetInfo returned non-object response")
        return payload

    async def async_get_list(self) -> list[str]:
        """Fetch public object list from GetList (supports struct and array responses)."""
        url = f"{self.resource}{ENDPOINT_GET_LIST}"
        payload = await self._request_get_json(url, allow_empty=True)
        if payload is None:
            return []
        if isinstance(payload, list):
            items: list[str] = []
            for entry in payload:
                if isinstance(entry, Mapping):
                    items.extend(self._flatten_list_tree(entry))
                elif entry:
                    items.append(str(entry))
            return items
        if isinstance(payload, dict):
            return self._flatten_list_tree(payload)
        return []

    def _flatten_list_tree(
        self, node: Mapping[str, Any], prefix: str = ""
    ) -> list[str]:
        """Flatten a nested dict response from GetList into dotted paths."""
        results: list[str] = []
        for key, value in node.items():
            full = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, Mapping) and value:
                results.extend(self._flatten_list_tree(value, full))
            else:
                results.append(full)
        return results

    async def async_get_object(self, object_path: str) -> Any:
        """Fetch a single object path and return its value."""
        encoded = _encode_get_path(object_path)
        url = f"{self.resource}{ENDPOINT_GET_OBJECT}?{encoded}"
        payload = await self._request_get_json(url)
        if not isinstance(payload, Mapping):
            raise TecoApiError(f"GetObject returned non-object response for '{object_path}'")
        value = extract_path(payload, object_path)
        if value is not None:
            self._record_var_count(object_path, count_leaf_values(value))
        return value

    async def async_get_manifest_pub(
        self,
        manifest_path: str = DEFAULT_MANIFEST_PATH,
        *,
        page_poll_delay: float = 0.03,
        max_page_retries: int = 12,
        max_pages: int = _MAX_MANIFEST_PAGES,
    ) -> str | None:
        """Fetch full TecoApi.pub text from a password-protected PLC fb_HAManifest block.

        Returns the reconstructed TecoApi.pub content (with '|' restored to newlines),
        or None if no fb_HAManifest block exists at manifest_path. Raises
        TecoApiManifestError if the block exists but failed to open TecoApi.pub.
        """
        async with self._manifest_lock:
            try:
                page_data = await self.async_get_object(manifest_path)
            except TecoApiObjectNotFoundError:
                return None

            if (
                not isinstance(page_data, Mapping)
                or str(page_data.get("apiType", "")).strip().lower() != API_TYPE_MANIFEST
            ):
                return None

            raw_last_err = page_data.get("apiLastErr")
            last_err = int(raw_last_err) if isinstance(raw_last_err, int) else None
            try:
                total_pages = int(page_data.get("apiTotalPages") or 0)
            except (TypeError, ValueError):
                total_pages = 0

            if page_data.get("apiError") is True or total_pages <= 0:
                raise TecoApiManifestError(
                    f"PLC manifest block '{manifest_path}' could not open TecoApi.pub"
                    + (f" (FileLib error {last_err})" if last_err else ""),
                    last_err=last_err,
                )

            if total_pages > max_pages:
                raise TecoApiManifestError(
                    f"PLC manifest '{manifest_path}' reported {total_pages} pages "
                    f"(exceeds safety ceiling of {max_pages} pages)"
                )

            expected_file_size = page_data.get("apiFileSize")

            async def _load_page(
                page_idx: int, initial: Mapping[str, Any] | None = None
            ) -> list[str]:
                data = initial
                if data is None or data.get("apiLoadedPage") != page_idx:
                    await self.async_put_object(
                        f"{manifest_path}.apiReqPage", int(page_idx)
                    )
                    for _attempt in range(max_page_retries):
                        if page_poll_delay > 0:
                            await asyncio.sleep(page_poll_delay)
                        fetched = await self.async_get_object(manifest_path)
                        if (
                            isinstance(fetched, Mapping)
                            and fetched.get("apiLoadedPage") == page_idx
                        ):
                            data = fetched
                            break
                    else:
                        raise TecoApiError(
                            f"Timed out waiting for PLC manifest '{manifest_path}' to load page {page_idx}"
                        )

                if (
                    isinstance(data, Mapping)
                    and expected_file_size is not None
                    and data.get("apiFileSize") is not None
                    and data.get("apiFileSize") != expected_file_size
                ):
                    raise TecoApiManifestError(
                        f"PLC manifest '{manifest_path}' changed size mid-transfer; retry required"
                    )

                chunks = data.get("apiChunks") if isinstance(data, Mapping) else None
                if not isinstance(chunks, list):
                    return []
                return [str(c) for c in chunks if isinstance(c, str) and c]

            collected: list[str] = []
            collected.extend(await _load_page(0, initial=page_data))
            for idx in range(1, total_pages):
                collected.extend(await _load_page(idx))

            # Best-effort reset back to page 0 for subsequent clients
            if total_pages > 1:
                with contextlib.suppress(TecoApiError):
                    await self.async_put_object(f"{manifest_path}.apiReqPage", 0)

            return "".join(collected).replace("|", "\n")

    async def async_get_objects(
        self,
        object_paths: Sequence[str],
        var_counts: Mapping[str, int] | None = None,
        *,
        propagate_single_oversize: bool = False,
    ) -> dict[str, Any]:
        """Fetch multiple object paths in TXV 005 37-compliant '&'-delimited batches."""
        if not object_paths:
            return {}

        unique_paths = list(dict.fromkeys(object_paths))
        merged_counts = dict(self._learned_var_counts)
        if var_counts:
            merged_counts.update(var_counts)

        now = time.monotonic()
        active_paths: list[str] = []
        leaf_fetch_paths: list[str] = []
        retry_quarantined: list[str] = []
        for path in unique_paths:
            retry_at = self._quarantined_objects.get(path)
            if retry_at is None:
                if path in self._leaf_fetch_roots:
                    leaf_fetch_paths.append(path)
                else:
                    active_paths.append(path)
            elif now >= retry_at:
                retry_quarantined.append(path)

        batches = plan_batches(
            active_paths,
            merged_counts,
            max_vars=self._max_vars_per_batch,
            max_query_length=self._max_query_length,
        )

        started = time.monotonic()
        merged_tree: dict[str, Any] = {}
        executed_batches = 0

        for batch in batches:
            tree, count = await self._fetch_batch_with_split(
                batch, propagate_single_oversize=propagate_single_oversize
            )
            deep_merge(merged_tree, tree)
            executed_batches += count

        for lf_path in leaf_fetch_paths:
            leaf_result = await self._fetch_oversized_root_by_leaves(lf_path)
            if leaf_result is not None:
                tree, count = leaf_result
                deep_merge(merged_tree, tree)
                executed_batches += count
            else:
                self._leaf_fetch_roots.discard(lf_path)
                tree, count = await self._fetch_batch_with_split(
                    [lf_path], propagate_single_oversize=propagate_single_oversize
                )
                deep_merge(merged_tree, tree)
                executed_batches += count

        # Probe any quarantined paths whose backoff expired individually so they cannot break valid batches
        for q_path in retry_quarantined:
            tree, count = await self._fetch_batch_with_split(
                [q_path], propagate_single_oversize=propagate_single_oversize
            )
            deep_merge(merged_tree, tree)
            executed_batches += count
            if extract_path(tree, q_path) is not None:
                self._quarantined_objects.pop(q_path, None)
                _LOGGER.info("Previously unavailable TecoApi object '%s' recovered", q_path)

        self.metrics.last_batch_count = executed_batches
        self.metrics.last_poll_ms = round((time.monotonic() - started) * 1000, 1)

        results: dict[str, Any] = {}
        for path in unique_paths:
            value = extract_path(merged_tree, path)
            results[path] = value
            if value is not None:
                self._record_var_count(path, count_leaf_values(value))

        return results

    async def _fetch_oversized_root_by_leaves(
        self, root_path: str
    ) -> tuple[dict[str, Any], int] | None:
        """Fetch an oversized struct root via its known leaf paths and deep-merge under the root."""
        leaves = self._root_leaves.get(root_path)
        if not leaves or len(leaves) <= 1:
            return None
        leaf_batches = plan_batches(
            leaves,
            {leaf: 1 for leaf in leaves},
            max_vars=self._max_vars_per_batch,
            max_query_length=self._max_query_length,
        )
        merged: dict[str, Any] = {}
        total_cnt = 0
        for leaf_batch in leaf_batches:
            sub_tree, cnt = await self._fetch_batch_with_split(leaf_batch)
            deep_merge(merged, sub_tree)
            total_cnt += cnt
        return merged, total_cnt

    async def _fetch_batch_with_split(
        self,
        batch: list[str],
        *,
        propagate_single_oversize: bool = False,
    ) -> tuple[dict[str, Any], int]:
        """Fetch a single batch, recursively splitting on PLC limits or missing paths."""
        query = "&".join(_encode_get_path(path) for path in batch)
        url = f"{self.resource}{ENDPOINT_GET_OBJECT}?{query}"

        try:
            payload = await self._request_get_json(url)
            if not isinstance(payload, dict):
                raise TecoApiError(f"GetObject returned non-object JSON for batch {batch[:2]}")
            return payload, 1
        except TecoApiTooManyVarsError as err:
            if err.max_vars is not None and err.max_vars > 0:
                learned_cap = max(1, err.max_vars - max(1, err.max_vars // 10))
                if learned_cap < self._max_vars_per_batch:
                    _LOGGER.info(
                        "PLC reported GetObject limit of %d variables; lowering batch cap from %d to %d",
                        err.max_vars,
                        self._max_vars_per_batch,
                        learned_cap,
                    )
                    self._max_vars_per_batch = learned_cap
            if len(batch) <= 1:
                oversized = batch[0]
                leaf_result = await self._fetch_oversized_root_by_leaves(oversized)
                if leaf_result is not None:
                    if len(self._leaf_fetch_roots) < _MAX_TRACKED_PATHS:
                        self._leaf_fetch_roots.add(oversized)
                    return leaf_result
                if propagate_single_oversize:
                    raise
                if self._quarantine_path(oversized):
                    _LOGGER.error(
                        "Single PLC object '%s' exceeded the PLC variable limit (%s); "
                        "quarantining for %ds so remaining objects stay available. "
                        "Upload TecoApi.pub, add fb_HAManifest, or split it into sub-objects",
                        oversized,
                        err,
                        int(self._quarantine_ttl),
                    )
                return {}, 1
            self.metrics.total_batch_splits += 1
            mid = len(batch) // 2
            _LOGGER.debug(
                "TecoApi batch of %d objects hit PLC limit; splitting into %d + %d",
                len(batch),
                mid,
                len(batch) - mid,
            )
            left_tree, left_cnt = await self._fetch_batch_with_split(
                batch[:mid], propagate_single_oversize=propagate_single_oversize
            )
            right_tree, right_cnt = await self._fetch_batch_with_split(
                batch[mid:], propagate_single_oversize=propagate_single_oversize
            )
            deep_merge(left_tree, right_tree)
            return left_tree, left_cnt + right_cnt
        except TecoApiObjectNotFoundError as err:
            if len(batch) <= 1:
                bad_path = batch[0]
                if self._quarantine_path(bad_path):
                    _LOGGER.warning(
                        "TecoApi object '%s' was rejected by PLC (%s); quarantining for %ds",
                        bad_path,
                        err,
                        int(self._quarantine_ttl),
                    )
                return {}, 1
            self.metrics.total_batch_splits += 1
            mid = len(batch) // 2
            _LOGGER.debug(
                "TecoApi batch of %d objects had a missing/unknown path; isolating via split",
                len(batch),
            )
            left_tree, left_cnt = await self._fetch_batch_with_split(
                batch[:mid], propagate_single_oversize=propagate_single_oversize
            )
            right_tree, right_cnt = await self._fetch_batch_with_split(
                batch[mid:], propagate_single_oversize=propagate_single_oversize
            )
            deep_merge(left_tree, right_tree)
            return left_tree, left_cnt + right_cnt

    async def async_put_object(self, object_path: str, value: Any) -> None:
        """Write a single value to the PLC via PutObject (with write priority)."""
        await self.async_put_objects({object_path: value})

    async def async_put_objects(self, values: Mapping[str, Any]) -> None:
        """Write one or more path->value pairs via PutObject (and SetObject for array elements)."""
        if not values:
            return

        struct_values = {k: v for k, v in values.items() if "[" not in k}
        array_values = {k: v for k, v in values.items() if "[" in k}

        # Validate & serialize upfront before acquiring PLC lock or sending partial writes
        for path, val in values.items():
            if val is None or not isinstance(val, (bool, int, float, str)):
                raise ValueError(
                    f"Unsupported scalar value type '{type(val).__name__}' for '{path}'"
                )

        put_body: bytes | None = None
        if struct_values:
            nested_payload = build_nested_put_payload(struct_values)
            put_body = dumps_teco_json(nested_payload)

        set_requests: list[tuple[str, str]] = []
        for arr_path, arr_val in array_values.items():
            norm_path = _normalize_set_object_path(arr_path)
            encoded_path = _encode_get_path(norm_path)
            encoded_val = quote(_format_set_object_value(arr_val), safe=".-")
            set_requests.append(
                (arr_path, f"{self.resource}{ENDPOINT_SET_OBJECT}?{encoded_path}={encoded_val}")
            )

        self._pending_writes += 1
        self._no_pending_writes.clear()
        started = time.monotonic()
        try:
            async with self._request_lock:
                if put_body is not None:
                    url = f"{self.resource}{ENDPOINT_PUT_OBJECT}"
                    headers = {"Content-Type": "application/json"}

                    self.metrics.total_put_requests += 1
                    try:
                        status, text = await self._send_with_auth(
                            "PUT", url, data=put_body, headers=headers
                        )
                    except (TimeoutError, aiohttp.ClientError) as err:
                        self.metrics.total_errors += 1
                        raise TecoApiConnectionError(
                            f"PutObject failed for {list(struct_values.keys())}: {err}"
                        ) from err

                    if status == 401:
                        self.metrics.total_errors += 1
                        raise TecoApiAuthError(
                            f"Authentication failed (HTTP {status}) on PutObject"
                        )

                    if status == 403:
                        self.metrics.total_errors += 1
                        self._check_teco_error_payload(text, status)
                        raise TecoApiError(
                            f"Write forbidden (HTTP 403) on PutObject: {text[:200]}"
                        )

                    if status == 200 and text and text.strip():
                        self._check_teco_error_payload(text, status)

                    if status not in (200, 204):
                        self.metrics.total_errors += 1
                        self._check_teco_error_payload(text, status)
                        raise TecoApiError(
                            f"PutObject failed (HTTP {status}): {text[:200]}"
                        )

                # TXV 005 37 p. 31: single array-element writes use GET SetObject?arr[idx]=val
                # with comma-separated multi-dim indices and unquoted string values.
                for arr_path, set_url in set_requests:
                    self.metrics.total_put_requests += 1
                    try:
                        status, text = await self._send_with_auth("GET", set_url)
                    except (TimeoutError, aiohttp.ClientError) as err:
                        self.metrics.total_errors += 1
                        raise TecoApiConnectionError(
                            f"SetObject failed for {arr_path}: {err}"
                        ) from err

                    if status == 401:
                        self.metrics.total_errors += 1
                        raise TecoApiAuthError(
                            f"Authentication failed (HTTP {status}) on SetObject"
                        )

                    if status == 403:
                        self.metrics.total_errors += 1
                        self._check_teco_error_payload(text, status)
                        raise TecoApiError(
                            f"Write forbidden (HTTP 403) on SetObject: {text[:200]}"
                        )

                    if status == 200 and text and text.strip():
                        self._check_teco_error_payload(text, status)

                    if status not in (200, 204):
                        self.metrics.total_errors += 1
                        self._check_teco_error_payload(text, status)
                        raise TecoApiError(
                            f"SetObject failed (HTTP {status}): {text[:200]}"
                        )

                self.metrics.last_put_ms = round(
                    (time.monotonic() - started) * 1000, 1
                )
        finally:
            self._pending_writes -= 1
            if self._pending_writes == 0:
                self._no_pending_writes.set()
