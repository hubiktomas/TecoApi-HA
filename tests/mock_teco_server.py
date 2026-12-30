"""Strict stateful TXV 005 37 TecoApi HTTP PLC simulator on 127.0.0.1.

Enforces real Tecomat Foxtrot / TC700 firmware constraints over live aiohttp HTTP sockets:
- Basic and strict RFC 2617 Digest (auth & auth-int) verifying uri == request.raw_path byte-for-byte,
  plus simulated stale-nonce (401.020) and unsupported-auth (403.022) responses.
- GetObject 256-char raw query limit (400.007), per-model leaf variable limit (413.004: 512 on
  CP-2000, 128 on CP-1xxx), literal array bracket check, and missing-variable rejection (400.005).
- PutObject 64-char JSON key limit (400.008), ASCII-only & no-scientific-notation check (400.009),
  strict UINT/USINT integer typing (400.015), and read-only variable rejection (403).
- SetObject unquoted values, comma-separated 2D array indices, and strict integer typing.
- Stateful PLC scan simulation for self-resetting pulse commands and paginated fb_HAManifest
  (3,840-byte pages = 16 x 240-char ASCII chunks with LF -> '|').
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

from aiohttp import web

_DIGEST_PAIR_RE = re.compile(r'(\w+)=(?:"([^"]*)"|([^\s,]*))')
_SCI_NOTATION_RE = re.compile(r"(?<![A-Za-z0-9_\"])[-+]?\d+(?:\.\d+)?[eE][+-]?\d+")
_ARRAY_PART_RE = re.compile(r"^(?P<name>[^\[]+)(?P<indices>(?:\[\d+(?:,\d+)*\])+)$")
_INDEX_GROUP_RE = re.compile(r"\[(\d+(?:,\d+)*)\]")


def _md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def verify_rfc2617_digest(
    auth_header: str,
    *,
    method: str,
    raw_path: str,
    body: bytes,
    username: str,
    password: str,
    realm: str,
    nonce: str,
) -> tuple[bool, str]:
    """Strictly verify RFC 2617 Digest header against the exact wire request.raw_path."""
    if not auth_header.startswith("Digest "):
        return False, "missing Digest prefix"
    params = {
        m.group(1).lower(): (m.group(2) if m.group(2) is not None else m.group(3))
        for m in _DIGEST_PAIR_RE.finditer(auth_header[7:])
    }
    if params.get("username") != username:
        return False, f"username mismatch: {params.get('username')!r}"
    if params.get("realm") != realm:
        return False, f"realm mismatch: {params.get('realm')!r}"
    if params.get("nonce") != nonce:
        return False, f"nonce mismatch: {params.get('nonce')!r}"
    if params.get("uri") != raw_path:
        return False, f"uri mismatch: digest={params.get('uri')!r} != wire={raw_path!r}"

    ha1 = _md5_hex(f"{username}:{realm}:{password}")
    qop = params.get("qop", "")
    if qop == "auth-int":
        body_hash = hashlib.md5(body).hexdigest()
        ha2 = _md5_hex(f"{method}:{raw_path}:{body_hash}")
    else:
        ha2 = _md5_hex(f"{method}:{raw_path}")

    if qop:
        expected = _md5_hex(
            f"{ha1}:{nonce}:{params.get('nc', '')}:{params.get('cnonce', '')}:{qop}:{ha2}"
        )
    else:
        expected = _md5_hex(f"{ha1}:{nonce}:{ha2}")

    if params.get("response") != expected:
        return False, f"response mismatch: got={params.get('response')} expected={expected}"
    return True, "ok"


def _count_leaves(val: Any) -> int:
    if isinstance(val, dict):
        return sum(_count_leaves(v) for v in val.values())
    if isinstance(val, list):
        return sum(_count_leaves(v) for v in val)
    return 1


def _collect_leaf_paths(tree: Any, prefix: str = "") -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    if isinstance(tree, dict):
        for k, v in tree.items():
            sub = f"{prefix}.{k}" if prefix else k
            out.extend(_collect_leaf_paths(v, sub))
    elif isinstance(tree, list):
        if tree and all(isinstance(row, list) for row in tree):
            for i, row in enumerate(tree):
                for j, item in enumerate(row):
                    out.append((f"{prefix}[{i},{j}]", item))
        else:
            for i, item in enumerate(tree):
                if isinstance(item, dict):
                    out.extend(_collect_leaf_paths(item, f"{prefix}[{i}]"))
                else:
                    out.append((f"{prefix}[{i}]", item))
    else:
        out.append((prefix, tree))
    return out


def _plc_type_for_value(path: str, val: Any, int_paths: set[str]) -> str:
    if isinstance(val, bool):
        return ".0 BOOL"
    if path in int_paths or isinstance(val, int):
        return "UINT"
    if isinstance(val, float):
        return "REAL"
    return "STRING[48]"


def _generate_tecoapi_pub(tree: dict[str, Any], int_paths: set[str]) -> str:
    """Generate a realistic Mosaic SendRoot/TecoApi.pub symbol map from the PLC tree."""
    lines = ["; Auto-generated Mosaic TecoApi.pub"]
    offset = 100
    for path, val in _collect_leaf_paths(tree):
        if path.startswith("Main.haManifest."):
            continue
        t = _plc_type_for_value(path, val, int_paths)
        lines.append(f"{path} R B {offset} {t}")
        offset += 8
    return "\r\n".join(lines) + "\r\n"


def _paginate_manifest(pub_bytes: bytes, page_idx: int) -> list[str]:
    """Exact replica of fb_HAManifest.ST 3,840-byte page chunking (16 x 240 ASCII chars)."""
    page_offset = page_idx * 3840
    chunks: list[str] = []
    for c in range(16):
        start = page_offset + c * 240
        if start >= len(pub_bytes):
            chunks.append("")
            continue
        slc = pub_bytes[start : start + 240]
        out = bytearray()
        for ch in slc:
            if ch == 0x0A:
                out.append(0x7C)  # LF -> '|'
            elif ch < 32 or ch >= 127 or ch in (0x22, 0x5C):
                out.append(0x20)
            else:
                out.append(ch)
        chunks.append(out.decode("ascii"))
    return chunks


def _extract_subtree(root: dict[str, Any], path: str) -> tuple[bool, Any]:
    """Extract a value from PLC tree and build the nested response dict matching path."""
    cur: Any = root
    parts = path.split(".")
    for part in parts:
        m = _ARRAY_PART_RE.match(part)
        if m:
            name = m.group("name")
            if not isinstance(cur, dict) or name not in cur:
                return False, None
            cur = cur[name]
            for grp in _INDEX_GROUP_RE.findall(m.group("indices")):
                for idx_s in grp.split(","):
                    idx = int(idx_s)
                    if not isinstance(cur, list) or idx >= len(cur):
                        return False, None
                    cur = cur[idx]
        else:
            if not isinstance(cur, dict) or part not in cur:
                return False, None
            cur = cur[part]
    return True, copy.deepcopy(cur)


def _insert_response_path(target: dict[str, Any], path: str, value: Any) -> None:
    """Place an extracted value at its exact dotted/indexed position in a GetObject response."""
    parts = path.split(".")
    cur = target
    for part in parts[:-1]:
        m = _ARRAY_PART_RE.match(part)
        if m:
            name = m.group("name")
            idxs = [
                int(x)
                for grp in _INDEX_GROUP_RE.findall(m.group("indices"))
                for x in grp.split(",")
            ]
            arr = cur.setdefault(name, [])
            for idx in idxs[:-1]:
                while len(arr) <= idx:
                    arr.append([])
                arr = arr[idx]
            while len(arr) <= idxs[-1]:
                arr.append({})
            if not isinstance(arr[idxs[-1]], dict):
                arr[idxs[-1]] = {}
            cur = arr[idxs[-1]]
        else:
            sub = cur.get(part)
            if not isinstance(sub, dict):
                sub = {}
                cur[part] = sub
            cur = sub

    last = parts[-1]
    m = _ARRAY_PART_RE.match(last)
    if m:
        name = m.group("name")
        idxs = [
            int(x)
            for grp in _INDEX_GROUP_RE.findall(m.group("indices"))
            for x in grp.split(",")
        ]
        arr = cur.setdefault(name, [])
        for idx in idxs[:-1]:
            while len(arr) <= idx:
                arr.append([])
            arr = arr[idx]
        while len(arr) <= idxs[-1]:
            arr.append(None)
        arr[idxs[-1]] = value
    else:
        if isinstance(cur.get(last), dict) and isinstance(value, dict):
            _deep_merge(cur[last], value)
        else:
            cur[last] = value


def _deep_merge(base: dict[str, Any], incoming: dict[str, Any]) -> None:
    for k, v in incoming.items():
        if isinstance(base.get(k), dict) and isinstance(v, dict):
            _deep_merge(base[k], v)
        else:
            base[k] = v


def _flatten_put_dict(payload: Mapping[str, Any], prefix: str = "") -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    for k, v in payload.items():
        sub = f"{prefix}.{k}" if prefix else k
        if isinstance(v, Mapping):
            out.extend(_flatten_put_dict(v, sub))
        else:
            out.append((sub, v))
    return out


def _check_max_key_len(payload: Any, limit: int = 64) -> str | None:
    if isinstance(payload, Mapping):
        for k, v in payload.items():
            if len(str(k)) > limit:
                return str(k)
            bad = _check_max_key_len(v, limit)
            if bad is not None:
                return bad
    elif isinstance(payload, list):
        for item in payload:
            bad = _check_max_key_len(item, limit)
            if bad is not None:
                return bad
    return None


@dataclass
class MockTecoPlcServer:
    """Stateful, strict TXV 005 37 TecoApi HTTP PLC simulator running on 127.0.0.1:0."""

    state: dict[str, Any]
    plc_info: dict[str, Any]
    int_paths: set[str] = field(default_factory=set)
    readonly_paths: set[str] = field(default_factory=set)
    auth_mode: str = "digest"  # "none" | "basic" | "digest" | "unsupported_digest"
    digest_qop: str = "auth"  # "auth" | "auth-int"
    username: str = "admin"
    password: str = "secret"
    realm: str = "TecoApi"
    nonce: str = "teco_nonce_001"
    stale_next_nonce: bool = False
    max_vars: int = 512
    max_query_len: int = 256
    get_list_mode: str = "overflow_empty"  # "list" | "overflow_empty" | "pub_too_big"
    encoding: str = "utf-8"
    enable_manifest: bool = True
    manifest_path: str = "Main.haManifest"
    pub_override: str | None = None

    # Request telemetry for assertions
    get_info_calls: int = 0
    get_list_calls: int = 0
    get_object_calls: int = 0
    put_object_calls: int = 0
    set_object_calls: int = 0
    err_413_count: int = 0
    request_log: list[tuple[str, str]] = field(default_factory=list)

    _runner: web.AppRunner | None = None
    port: int = 0
    _pub_bytes: bytes = b""

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/TecoApi/"

    @property
    def pub_text(self) -> str:
        return self._pub_bytes.decode("cp1250", errors="replace")

    def rebuild_manifest(self) -> None:
        """Rebuild TecoApi.pub bytes and refresh Main.haManifest page 0."""
        pub_str = self.pub_override or _generate_tecoapi_pub(self.state, self.int_paths)
        self._pub_bytes = pub_str.encode("cp1250", errors="replace")
        if not self.enable_manifest:
            return
        total_pages = max(1, (len(self._pub_bytes) + 3839) // 3840)
        parts = self.manifest_path.split(".")
        parent = self.state
        for p in parts[:-1]:
            parent = parent.setdefault(p, {})
        parent[parts[-1]] = {
            "apiType": "manifest",
            "apiFileSize": len(self._pub_bytes),
            "apiPageSize": 3840,
            "apiTotalPages": total_pages,
            "apiReqPage": 0,
            "apiLoadedPage": 0,
            "apiError": False,
            "apiLastErr": 0,
            "apiReload": False,
            "apiChunks": _paginate_manifest(self._pub_bytes, 0),
        }
        self.int_paths.add(f"{self.manifest_path}.apiReqPage")

    async def start(self) -> str:
        self.rebuild_manifest()
        app = web.Application()
        app.router.add_route("*", "/TecoApi/{endpoint}", self._handle)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        self.port = site._server.sockets[0].getsockname()[1]
        return self.base_url

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None

    def _json_response(self, payload: Any, *, status: int = 200) -> web.Response:
        raw = json.dumps(payload, ensure_ascii=False).encode(self.encoding)
        return web.Response(status=status, body=raw, content_type="application/json")

    def _error_response(self, http_status: int, code: str, message: str) -> web.Response:
        return self._json_response(
            {"error": {"code": code, "message": message}}, status=http_status
        )

    def _check_auth(self, request: web.Request, body: bytes) -> web.Response | None:
        if self.auth_mode == "none":
            return None
        auth = request.headers.get("Authorization", "")
        if self.auth_mode == "unsupported_digest":
            return self._error_response(403, "403.022", "Unsupported authentication method")
        if self.auth_mode == "basic":
            expected = "Basic " + base64.b64encode(
                f"{self.username}:{self.password}".encode()
            ).decode("ascii")
            if auth != expected:
                return web.Response(
                    status=401,
                    headers={"WWW-Authenticate": f'Basic realm="{self.realm}"'},
                    text="Unauthorized",
                )
            return None
        if self.auth_mode == "digest":
            if self.stale_next_nonce and auth.startswith("Digest "):
                self.stale_next_nonce = False
                self.nonce = f"{self.nonce}_rot"
                return web.Response(
                    status=401,
                    body=json.dumps(
                        {"error": {"code": "401.020", "message": "Stale nonce"}}
                    ).encode("utf-8"),
                    content_type="application/json",
                    headers={
                        "WWW-Authenticate": (
                            f'Digest realm="{self.realm}", qop="{self.digest_qop}", '
                            f'nonce="{self.nonce}", stale="true"'
                        )
                    },
                )
            ok, reason = verify_rfc2617_digest(
                auth,
                method=request.method,
                raw_path=request.raw_path,
                body=body,
                username=self.username,
                password=self.password,
                realm=self.realm,
                nonce=self.nonce,
            )
            if not ok:
                return web.Response(
                    status=401,
                    body=json.dumps(
                        {"error": {"code": "401.023", "message": reason}}
                    ).encode("utf-8"),
                    content_type="application/json",
                    headers={
                        "WWW-Authenticate": (
                            f'Digest realm="{self.realm}", qop="{self.digest_qop}", '
                            f'nonce="{self.nonce}"'
                        )
                    },
                )
        return None

    def _apply_write_to_plc(self, path: str, value: Any) -> web.Response | None:
        """Validate type/permissions, mutate state, and run simulated Foxtrot scan logic."""
        if path in self.readonly_paths:
            return self._error_response(403, "403.001", f"Variable '{path}' is read-only")
        if path in self.int_paths and (isinstance(value, bool) or not isinstance(value, int)):
            return self._error_response(
                400, "400.015", f"Wrong type for integer variable '{path}': {value!r}"
            )

        # Resolve parent container
        parts = path.split(".")
        cur: Any = self.state
        for part in parts[:-1]:
            m = _ARRAY_PART_RE.match(part)
            if m:
                name = m.group("name")
                if not isinstance(cur, dict) or name not in cur:
                    return self._error_response(400, "400.005", f"Variable '{path}' is not found")
                cur = cur[name]
                for grp in _INDEX_GROUP_RE.findall(m.group("indices")):
                    for idx_s in grp.split(","):
                        cur = cur[int(idx_s)]
            else:
                if not isinstance(cur, dict) or part not in cur:
                    return self._error_response(400, "400.005", f"Variable '{path}' is not found")
                cur = cur[part]

        leaf = parts[-1]
        m = _ARRAY_PART_RE.match(leaf)
        if m:
            name = m.group("name")
            if not isinstance(cur, dict) or name not in cur:
                return self._error_response(400, "400.005", f"Variable '{path}' is not found")
            arr = cur[name]
            idxs = [
                int(x)
                for grp in _INDEX_GROUP_RE.findall(m.group("indices"))
                for x in grp.split(",")
            ]
            for idx in idxs[:-1]:
                arr = arr[idx]
            arr[idxs[-1]] = value
            return None

        if not isinstance(cur, dict) or leaf not in cur:
            return self._error_response(400, "400.005", f"Variable '{path}' is not found")

        cur[leaf] = value
        self._run_plc_scan_side_effects(cur, leaf, value, path)
        return None

    def _run_plc_scan_side_effects(
        self, obj: dict[str, Any], leaf: str, value: Any, full_path: str
    ) -> None:
        """Simulate Foxtrot single-scan FB reactions & self-resetting pulse booleans."""
        # Manifest pagination (fb_HAManifest)
        if full_path == f"{self.manifest_path}.apiReqPage" and isinstance(value, int):
            total_pages = max(1, (len(self._pub_bytes) + 3839) // 3840)
            page = max(0, min(value, total_pages - 1))
            obj["apiLoadedPage"] = page
            obj["apiChunks"] = _paginate_manifest(self._pub_bytes, page)
            return

        # Lights & relays
        if leaf in ("apiLightOn", "apiRelayOn") and value is True:
            obj["apiOut"] = True
            obj[leaf] = False
        elif leaf in ("apiLightOff", "apiRelayOff") and value is True:
            obj["apiOut"] = False
            obj[leaf] = False
        elif leaf in ("apiLightToggle", "apiRelayToggle") and value is True:
            obj["apiOut"] = not bool(obj.get("apiOut", False))
            obj[leaf] = False
        elif leaf == "apiTriggerPulse" and value is True:
            obj["apiOut"] = True
            obj[leaf] = False
        # Covers (fb_HAJalousie)
        elif leaf == "apiUp" and value is True:
            obj["apiOutUp"] = True
            obj["apiOutDw"] = False
            obj[leaf] = False
        elif leaf == "apiDw" and value is True:
            obj["apiOutUp"] = False
            obj["apiOutDw"] = True
            obj[leaf] = False
        elif leaf == "apiStop" and value is True:
            if "apiOutUp" in obj:
                obj["apiOutUp"] = False
                obj["apiOutDw"] = False
            if "apiOutOpen" in obj:
                obj["apiOutOpen"] = False
                obj["apiOutClose"] = False
            obj[leaf] = False
        elif leaf in ("apiRotUp", "apiRotDw") and value is True:
            obj[leaf] = False
        elif leaf == "apiSetPosition" and obj.get("apiType") == "cover":
            obj["apiPosit"] = int(value)
        # Heating valve (fb_HAValve)
        elif leaf == "apiSetPosition" and obj.get("apiClass") == "heating":
            obj["apiOut"] = float(value)
            obj["apiCurrentPosition"] = float(value)
        # Water valve (fb_HAWaterValve)
        elif leaf == "apiOpen" and value is True:
            obj["apiOutOpen"] = True
            obj["apiOutClose"] = False
            obj["apiPosit"] = 0
            obj[leaf] = False
        elif leaf == "apiClose" and value is True:
            obj["apiOutOpen"] = False
            obj["apiOutClose"] = True
            obj["apiPosit"] = 100
            obj[leaf] = False
        # Button virtual triggers
        elif leaf == "apiClick" and value is True:
            obj["apiClickCnt"] = (int(obj.get("apiClickCnt", 0)) + 1) % 256
            obj[leaf] = False
        elif leaf == "apiPress" and value is True:
            obj["apiPressCnt"] = (int(obj.get("apiPressCnt", 0)) + 1) % 256
            obj[leaf] = False
        # Jablotron sections & PGs
        elif leaf.startswith("apiSection") and value is True:
            m = re.match(r"^apiSection(\d+)(Arm|ArmPart|Disarm)$", leaf)
            if m:
                n, action = m.group(1), m.group(2)
                if obj.get("apiComOk", True):
                    obj[f"apiSection{n}Armed"] = action == "Arm"
                    obj[f"apiSection{n}ArmedPart"] = action == "ArmPart"
                    obj[f"apiSection{n}Ready"] = action == "Disarm"
                    obj[f"apiSection{n}Off"] = False
                obj[leaf] = False
        elif leaf.startswith("apiPG") and value is True:
            m = re.match(r"^apiPG(\d+)(On|Off)$", leaf)
            if m:
                n, action = m.group(1), m.group(2)
                if obj.get("apiComOk", True):
                    obj[f"apiPG{n}Status"] = action == "On"
                obj[leaf] = False

    async def _handle(self, request: web.Request) -> web.StreamResponse:
        body = await request.read()
        self.request_log.append((request.method, request.raw_path))

        auth_err = self._check_auth(request, body)
        if auth_err is not None:
            return auth_err

        endpoint = request.match_info["endpoint"]
        raw_qs = request.raw_path.split("?", 1)[1] if "?" in request.raw_path else ""

        if endpoint == "GetInfo":
            self.get_info_calls += 1
            return self._json_response(self.plc_info)

        if endpoint == "GetList":
            self.get_list_calls += 1
            if self.get_list_mode == "pub_too_big":
                return self._error_response(500, "500.011", "Public file is too big")
            if self.get_list_mode == "overflow_empty":
                return web.Response(status=200, text="")
            leaves = [p for p, _ in _collect_leaf_paths(self.state)]
            return self._json_response(leaves)

        if endpoint == "GetObject":
            self.get_object_calls += 1
            if len(raw_qs) > self.max_query_len:
                return self._error_response(
                    400, "400.007", f"Query string exceeds {self.max_query_len} characters"
                )
            if "%5B" in raw_qs.upper() or "%5D" in raw_qs.upper():
                return self._error_response(
                    400, "400.005", "Percent-encoded brackets rejected by TXV 005 37"
                )
            req_paths = [unquote(p) for p in raw_qs.split("&") if p]
            if not req_paths:
                return self._error_response(400, "400.006", "No variable specified")

            resp_tree: dict[str, Any] = {}
            total_leaves = 0
            for p in req_paths:
                found, val = _extract_subtree(self.state, p)
                if not found:
                    return self._error_response(
                        400, "400.005", f"Variable '{p}' is not found"
                    )
                total_leaves += _count_leaves(val)
                if total_leaves > self.max_vars:
                    self.err_413_count += 1
                    return self._error_response(
                        413,
                        "413.004",
                        f"Too many variables (maximum is {self.max_vars})",
                    )
                _insert_response_path(resp_tree, p, val)
            return self._json_response(resp_tree)

        if endpoint == "PutObject" and request.method == "PUT":
            self.put_object_calls += 1
            if any(b > 127 for b in body):
                return self._error_response(400, "400.009", "Non-ASCII byte in PutObject JSON")
            text = body.decode("ascii")
            if _SCI_NOTATION_RE.search(text):
                return self._error_response(
                    400, "400.009", "Scientific notation not supported by TecoApi"
                )
            try:
                payload = json.loads(text)
            except json.JSONDecodeError as err:
                return self._error_response(400, "400.009", f"JSON syntax error: {err}")
            if not isinstance(payload, dict):
                return self._error_response(400, "400.009", "Expected JSON object")
            too_long_key = _check_max_key_len(payload, limit=64)
            if too_long_key is not None:
                return self._error_response(
                    400, "400.008", f"JSON key '{too_long_key}' exceeds 64 chars"
                )
            for flat_path, val in _flatten_put_dict(payload):
                err_resp = self._apply_write_to_plc(flat_path, val)
                if err_resp is not None:
                    return err_resp
            return web.Response(status=204)

        if endpoint == "SetObject" and request.method == "GET":
            self.set_object_calls += 1
            if "=" not in raw_qs:
                return self._error_response(400, "400.018", "Missing '=' in SetObject")
            raw_path_part, raw_val_part = raw_qs.split("=", 1)
            if "%5B" in raw_path_part.upper() or "%5D" in raw_path_part.upper():
                return self._error_response(
                    400, "400.005", "Percent-encoded brackets rejected by TXV 005 37"
                )
            if "+" in raw_val_part:
                return self._error_response(
                    400, "400.009", "Unencoded '+' in SetObject value"
                )
            var_path = unquote(raw_path_part)
            val_str = unquote(raw_val_part)
            if not val_str.isascii():
                return self._error_response(400, "400.009", "Non-ASCII value in SetObject")

            # Parse scalar matching TXV 005 37 unquoted SetObject conventions
            parsed_val: Any
            if val_str == "true":
                parsed_val = True
            elif val_str == "false":
                parsed_val = False
            elif re.fullmatch(r"-?\d+", val_str):
                parsed_val = int(val_str)
            elif re.fullmatch(r"-?\d+\.\d+", val_str):
                parsed_val = float(val_str)
            else:
                parsed_val = val_str

            err_resp = self._apply_write_to_plc(var_path, parsed_val)
            if err_resp is not None:
                return err_resp
            return web.Response(status=204)

        return self._error_response(404, "404.001", f"Unknown endpoint '{endpoint}'")


def build_cp2000_mock_plc(
    *,
    auth_mode: str = "digest",
    digest_qop: str = "auth",
    get_list_mode: str = "overflow_empty",
    encoding: str = "utf-8",
) -> MockTecoPlcServer:
    """Build a realistic Foxtrot CP-2000 PLC covering all 11 HA platforms + fb_HAManifest."""
    state: dict[str, Any] = {
        "Main": {
            "lightLiving": {
                "apiName": "Obývák světlo" if encoding == "cp1250" else "Living light",
                "apiType": "light",
                "apiClass": "onoff",
                "apiArea": "Livingroom",
                "apiLightOn": False,
                "apiLightOff": False,
                "apiLightToggle": False,
                "apiTimeLimitSec": 60,
                "apiOut": False,
            },
            "relayGarden": {
                "apiName": "Garden irrigation",
                "apiType": "switch",
                "apiClass": "switch",
                "apiArea": "Garden",
                "apiRelayOn": False,
                "apiRelayOff": False,
                "apiPulseTimeSec": 300,
                "apiTriggerPulse": False,
                "apiOut": False,
            },
            "blindLiving": {
                "apiName": "Living blind",
                "apiType": "cover",
                "apiClass": "blind",
                "apiArea": "Livingroom",
                "apiUp": False,
                "apiDw": False,
                "apiStop": False,
                "apiRotUp": False,
                "apiRotDw": False,
                "apiBlockLatched": False,
                "apiSetPosition": 40,
                "apiOutUp": False,
                "apiOutDw": False,
                "apiPosit": 40,
            },
            "valveWater": {
                "apiName": "Main water",
                "apiType": "valve",
                "apiClass": "water",
                "apiOpen": False,
                "apiClose": False,
                "apiStop": False,
                "apiOutOpen": False,
                "apiOutClose": False,
                "apiPosit": 0,
            },
            "chcLiving": {
                "apiName": "Valve living",
                "apiArea": "Livingroom",
                "valve": {
                    "apiName": "Valve living",
                    "apiType": "valve",
                    "apiClass": "heating",
                    "apiSetPosition": 50.0,
                    "apiCurrentPosition": 50.0,
                    "apiOut": 50.0,
                    "apiRun": False,
                },
                "internalTemp": {
                    "apiName": "Valve internal temp",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 24.5,
                    "apiUnits": "C",
                    "apiOffset": 0.0,
                },
            },
            "crcLiving": {
                "apiName": "Livingroom",
                "apiArea": "Livingroom",
                "apiMinTemp": 15.0,
                "apiMaxTemp": 30.0,
                "apiSetTemp": 22.0,
                "apiHvacMode": True,
                "apiHeatingActive": True,
                "apiRoomCO2": 620.0,
                "roomTemp": {
                    "apiName": "Livingroom temp",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 21.5,
                    "apiUnits": "C",
                },
                "roomHumidity": {
                    "apiName": "Livingroom humidity",
                    "apiType": "sensor",
                    "apiClass": "humidity",
                    "apiValue": 48.0,
                    "apiUnits": "%",
                },
                "floorTemp": {
                    "apiName": "Livingroom floor",
                    "apiType": "sensor",
                    "apiClass": "temperature",
                    "apiValue": 24.8,
                    "apiUnits": "C",
                },
            },
            "pirHall": {
                "apiName": "PIR hall",
                "apiType": "sensor",
                "apiClass": "motion",
                "apiOut": False,
                "apiDelaySec": 1.0,
            },
            "luxOutdoor": {
                "apiName": "Outdoor lux",
                "apiType": "sensor",
                "apiClass": "illuminance",
                "apiValue": 350,
                "apiOut": False,
                "apiMinLevel": 200,
                "apiUnits": "lx",
            },
            "btnWall": {
                "apiName": "Wall button",
                "apiType": "event",
                "apiClass": "button",
                "apiClick": False,
                "apiPress": False,
                "apiClickCnt": 250,
                "apiPressCnt": 5,
            },
            "heatingManager": {
                "apiName": "Heating Manager",
                "apiType": "heating_manager",
                "apiArea": "Heating",
                "apiHeatingSeason": True,
                "apiMinOpenAreaPct": 35.0,
                "apiOpenAreaPct": 42.5,
                "apiBypassActive": False,
                "apiActiveZones": 3,
                "apiExerciseActive": False,
            },
            "jablotron": {
                "apiName": "Home Alarm",
                "apiType": "alarm",
                "apiArea": "Security",
                "apiComOk": True,
                "apiCommErr": False,
                "apiSection1Name": "House",
                "apiSection1Enabled": True,
                "apiSection1Arm": False,
                "apiSection1ArmPart": False,
                "apiSection1Disarm": False,
                "apiSection1Armed": False,
                "apiSection1ArmedPart": False,
                "apiSection1Ready": True,
                "apiSection1Off": False,
                "apiSection1FireAlarm": False,
                "apiSection1FloodAlarm": False,
                "apiPG1Name": "Gate",
                "apiPG1Enabled": True,
                "apiPG1On": False,
                "apiPG1Off": False,
                "apiPG1Status": False,
                "apiPerf1Name": "Front door",
                "apiPerf1Class": "door",
                "apiPerf1Enabled": True,
                "apiPerf1Open": False,
            },
            "arr": [10, 20, 30],
            "mat": [[1.0, 2.0], [3.0, 4.0]],
            "arrStr": ["a", "b", "c"],
        }
    }

    int_paths = {
        "Main.lightLiving.apiTimeLimitSec",
        "Main.relayGarden.apiPulseTimeSec",
        "Main.blindLiving.apiSetPosition",
        "Main.luxOutdoor.apiMinLevel",
        "Main.arr[0]",
        "Main.arr[1]",
        "Main.arr[2]",
    }

    plc_info = {
        "api": {"version": "TecoApi v1.0.2"},
        "plc": {
            "family": "F2x",
            "type": "CP2000",
            "serialNumber": "SN 2000",
            "version": "F2x CP2000I v2.6.082",
            "mode": "RUN ",
            "uptime_s": "86400",
            "mac": "00:11:22:33:44:55",
            "userProg": {
                "name": "DEMO_HOUSE v1.0.0.0",
                "stamp": "STAMP_V1",
                "resources": {
                    "usedCode": 80000,
                    "maxCode": 1048572,
                    "usedR": 45000,
                    "maxR": 327680,
                    "usedRetain": 4096,
                    "maxRetain": 49152,
                },
            },
            "storage": {"internal": {"free_KB": 120000}},
        },
    }

    return MockTecoPlcServer(
        state=state,
        plc_info=plc_info,
        int_paths=int_paths,
        readonly_paths={"Main.pirHall.apiOut"},
        auth_mode=auth_mode,
        digest_qop=digest_qop,
        max_vars=512,
        get_list_mode=get_list_mode,
        encoding=encoding,
        enable_manifest=True,
    )


def build_cp1000_mock_plc(*, auth_mode: str = "digest") -> MockTecoPlcServer:
    """Build a strict 128-var Foxtrot CP-1000 PLC hosting a 150-var fb_HAJablotron block."""
    jablo: dict[str, Any] = {
        "apiName": "Home Alarm",
        "apiType": "alarm",
        "apiArea": "Security",
        "apiComOk": True,
        "apiCommErr": False,
    }
    for s in range(1, 6):
        jablo[f"apiSection{s}Name"] = f"Section {s}"
        jablo[f"apiSection{s}Enabled"] = s == 1
        jablo[f"apiSection{s}Arm"] = False
        jablo[f"apiSection{s}ArmPart"] = False
        jablo[f"apiSection{s}Disarm"] = False
        jablo[f"apiSection{s}Off"] = False
        jablo[f"apiSection{s}Blocked"] = False
        jablo[f"apiSection{s}Service"] = False
        jablo[f"apiSection{s}Ready"] = True
        jablo[f"apiSection{s}ArmedPart"] = False
        jablo[f"apiSection{s}Armed"] = False
        jablo[f"apiSection{s}Maintenance"] = False
        jablo[f"apiSection{s}IntWarning"] = False
        jablo[f"apiSection{s}ExtWarning"] = False
        jablo[f"apiSection{s}FireAlarm"] = False
        jablo[f"apiSection{s}IntruderAlarm"] = False
        jablo[f"apiSection{s}PanicAlarm"] = False
        jablo[f"apiSection{s}FloodAlarm"] = False
    for pg in range(1, 8):
        jablo[f"apiPG{pg}Name"] = f"PG {pg}"
        jablo[f"apiPG{pg}Enabled"] = pg == 1
        jablo[f"apiPG{pg}On"] = False
        jablo[f"apiPG{pg}Off"] = False
        jablo[f"apiPG{pg}Status"] = False
    for p in range(1, 6):
        jablo[f"apiPerf{p}Name"] = f"Door {p}"
        jablo[f"apiPerf{p}Class"] = "door"
        jablo[f"apiPerf{p}Enabled"] = p == 1
        jablo[f"apiPerf{p}Open"] = False

    assert len(jablo) == 150, f"Expected 150 fb_HAJablotron vars, got {len(jablo)}"

    state: dict[str, Any] = {
        "Main": {
            "lightHall": {
                "apiName": "Hall light",
                "apiType": "light",
                "apiClass": "onoff",
                "apiLightOn": False,
                "apiLightOff": False,
                "apiOut": False,
            },
            "jablotron": jablo,
        }
    }
    plc_info = {
        "api": {"version": "TecoApi v1.0.2"},
        "plc": {
            "family": "F1x",
            "type": "CP1000",
            "serialNumber": "SN 1000",
            "version": "CP1000 v10.8",
            "mode": "RUN ",
            "uptime_s": "3600",
            "mac": "AA:BB:CC:DD:EE:01",
            "userProg": {"name": "CP1000_DEMO", "stamp": "CP1_V1"},
        },
    }
    return MockTecoPlcServer(
        state=state,
        plc_info=plc_info,
        auth_mode=auth_mode,
        max_vars=128,
        get_list_mode="overflow_empty",
        enable_manifest=True,
    )
