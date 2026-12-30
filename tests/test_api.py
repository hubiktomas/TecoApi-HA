"""Tests for TecoApiClient batching, splitting, auth, and PutObject."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.ha_stubs import install_stubs  # noqa: E402

install_stubs()

from custom_components.tecoapi.api import (  # noqa: E402
    _MAX_TRACKED_PATHS,
    TecoApiAuthError,
    TecoApiClient,
    TecoApiError,
    TecoApiManifestError,
    TecoApiPubTooBigError,
    TecoApiTooManyVarsError,
    _build_digest_header,
    build_nested_put_payload,
    count_leaf_values,
    deep_merge,
    dumps_teco_json,
    extract_path,
    normalize_resource_url,
    plan_batches,
)


class _FakeResponse:
    def __init__(
        self,
        status: int,
        body: str | bytes = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.status = status
        self._body = body
        self.headers = headers or {}

    async def read(self) -> bytes:
        if isinstance(self._body, bytes):
            return self._body
        return self._body.encode("utf-8")

    async def text(self) -> str:
        if isinstance(self._body, bytes):
            return self._body.decode("utf-8")
        return self._body

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None


class _FakeSession:
    def __init__(self, handler) -> None:
        self._handler = handler
        self.requests: list[tuple[str, str, bytes | None, dict]] = []

    def get(self, url: object, headers: dict | None = None, **kwargs) -> _FakeResponse:
        url_str = str(url)
        self.requests.append(("GET", url_str, None, headers or {}))
        return self._handler("GET", url_str, None, headers or {})

    def put(
        self,
        url: object,
        data: bytes | None = None,
        headers: dict | None = None,
        **kwargs,
    ) -> _FakeResponse:
        url_str = str(url)
        self.requests.append(("PUT", url_str, data, headers or {}))
        return self._handler("PUT", url_str, data, headers or {})


class TestTecoApiHelpers(unittest.TestCase):
    """Test pure helper utilities."""

    def test_normalize_resource_url(self) -> None:
        self.assertEqual(
            normalize_resource_url("192.168.1.100"),
            "http://192.168.1.100/TecoApi/",
        )
        self.assertEqual(
            normalize_resource_url("http://192.168.1.100/TecoApi"),
            "http://192.168.1.100/TecoApi/",
        )
        self.assertEqual(
            normalize_resource_url("https://plc.local/TecoApi/"),
            "https://plc.local/TecoApi/",
        )
        with self.assertRaises(ValueError):
            normalize_resource_url("   ")
        # H1: Reject unsupported schemes, empty host, and embedded credentials
        for bad_url in (
            "file:///etc/passwd",
            "ftp://192.168.1.100",
            "http:///TecoApi/",
            "http://admin:secret@192.168.1.100/TecoApi/",
        ):
            with self.assertRaises(ValueError):
                normalize_resource_url(bad_url)

    def test_digest_header_escaping_and_crlf_rejection(self) -> None:
        hdr = _build_digest_header(
            'u"ser\\1',
            "pw",
            "GET",
            "http://192.168.1.100/TecoApi/GetInfo",
            {"realm": 'Teco"Api', "nonce": "n1", "qop": "auth"},
            1,
        )
        self.assertIn(r'username="u\"ser\\1"', hdr)
        self.assertIn(r'realm="Teco\"Api"', hdr)
        with self.assertRaises(TecoApiAuthError):
            _build_digest_header(
                "bad\r\nuser",
                "pw",
                "GET",
                "http://192.168.1.100/TecoApi/GetInfo",
                {"realm": "TecoApi", "nonce": "n1"},
                1,
            )

    def test_extract_path_nested_and_array(self) -> None:
        tree = {
            "Main": {
                "lightHall": {"apiOut": True},
                "arr": [{"val": 10}, {"val": 20}],
                "mat": [[1, 2, 3], [4, 5, 6]],
            }
        }
        self.assertIs(extract_path(tree, "Main.lightHall.apiOut"), True)
        self.assertEqual(extract_path(tree, "Main.arr[1].val"), 20)
        # C2: Multidimensional arrays in both bracket and Mosaic comma notation
        self.assertEqual(extract_path(tree, "Main.mat[1][2]"), 6)
        self.assertEqual(extract_path(tree, "Main.mat[1,2]"), 6)
        self.assertIsNone(extract_path(tree, "Main.mat[5][0]"))
        self.assertIsNone(extract_path(tree, "Main.arr[5].val"))
        self.assertIsNone(extract_path(tree, "Main.lightHall[0]"))
        self.assertIsNone(extract_path(tree, "Main.missing.x"))

    def test_deep_merge(self) -> None:
        a = {"Main": {"light1": {"apiOut": True}}}
        b = {"Main": {"pir1": {"apiOut": False}}}
        deep_merge(a, b)
        self.assertIn("light1", a["Main"])
        self.assertIn("pir1", a["Main"])

    def test_plan_batches_respects_vars_and_query_length(self) -> None:
        paths = [f"Main.obj{i}" for i in range(10)]
        counts = {p: 100 for p in paths}
        batches = plan_batches(paths, counts, max_vars=350, max_query_length=240)
        # 3 objects = 300 vars <= 350, 4 objects = 400 > 350 -> 4 batches (3, 3, 3, 1)
        self.assertEqual([len(b) for b in batches], [3, 3, 3, 1])

        # TXV 005 37 256-char query limit enforced
        q_batches = plan_batches(paths, counts, max_vars=1000, max_query_length=35)
        self.assertTrue(all(len("&".join(b)) <= 35 for b in q_batches))

    def test_teco_json_nested_and_no_scientific_notation(self) -> None:
        nested = build_nested_put_payload(
            {"Main.chcZone1LongControllerName.valve.apiSetPosition": 1e-07}
        )
        self.assertEqual(
            nested,
            {"Main": {"chcZone1LongControllerName": {"valve": {"apiSetPosition": 1e-07}}}},
        )
        raw = dumps_teco_json(nested).decode("ascii")
        self.assertNotIn("e-", raw.lower())
        # TA-021: full precision preserved without rounding away small decimals
        self.assertIn("0.0000001", raw)
        with self.assertRaises(ValueError):
            dumps_teco_json({"x": float("nan")})
        with self.assertRaises(ValueError):
            dumps_teco_json({"x": float("inf")})
        # TA-013: non-ASCII, >255-char strings, and None rejected instead of silently dropped
        with self.assertRaises(ValueError):
            dumps_teco_json({"s": "Český"})
        with self.assertRaises(ValueError):
            dumps_teco_json({"s": "x" * 256})
        with self.assertRaises(ValueError):
            dumps_teco_json({"n": None})
        self.assertEqual(
            dumps_teco_json({"s": "hello", "a": [1, True]}).decode("ascii"),
            '{"s":"hello","a":[1,true]}',
        )


class TestTecoApiClient(unittest.IsolatedAsyncioTestCase):
    """Test async TecoApiClient behavior."""

    async def test_batched_get_and_auto_split_on_413_004(self) -> None:
        store = {
            "Main.a": {"apiOut": True, "apiName": "A"},
            "Main.b": {"apiOut": False, "apiName": "B"},
            "Main.c": {"apiOut": True, "apiName": "C"},
            "Main.d": {"apiOut": False, "apiName": "D"},
        }

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            query = url.split("?", 1)[1]
            req_paths = query.split("&")
            # Simulate CP-2000 413.004 if more than 2 objects requested together
            if len(req_paths) > 2:
                return _FakeResponse(
                    200,
                    json.dumps(
                        {
                            "error": {
                                "code": "413.004",
                                "message": "Too many variables (maximum is 512)",
                            }
                        }
                    ),
                )
            tree: dict = {"Main": {}}
            for p in req_paths:
                key = p.split(".", 1)[1]
                tree["Main"][key] = store[p]
            return _FakeResponse(200, json.dumps(tree))

        session = _FakeSession(handler)
        client = TecoApiClient(session, "192.168.1.100", "user", "pass", max_vars_per_batch=500)

        result = await client.async_get_objects(list(store.keys()))
        self.assertEqual(result, store)
        self.assertEqual(client.metrics.total_batch_splits, 1)
        self.assertEqual(client.learned_var_counts["Main.a"], 2)
        self.assertEqual(count_leaf_values(store["Main.a"]), 2)
        # M1: dynamic runtime cap learned from "maximum is 512" -> lowered below 500 to 461
        self.assertEqual(client._max_vars_per_batch, 461)

    async def test_dynamic_batch_cap_adaptation_on_413_004(self) -> None:
        """M1: CP-1xxx (128) or older CP-2xxx (256) 413.004 auto-lowers _max_vars_per_batch."""
        store = {f"Main.o{i}": {f"v{j}": j for j in range(50)} for i in range(4)}

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            req_paths = url.split("?", 1)[1].split("&")
            if len(req_paths) * 50 > 128:
                return _FakeResponse(
                    413,
                    json.dumps(
                        {
                            "error": {
                                "code": "413.004",
                                "message": "Too many variables (maximum is 128)",
                            }
                        }
                    ),
                )
            tree: dict = {"Main": {}}
            for p in req_paths:
                tree["Main"][p.split(".", 1)[1]] = store[p]
            return _FakeResponse(200, json.dumps(tree))

        client = TecoApiClient(_FakeSession(handler), "192.168.1.100", max_vars_per_batch=250)
        res1 = await client.async_get_objects(list(store.keys()))
        self.assertEqual(res1, store)
        # 128 - max(1, 128 // 10) = 116 -> fits 2 objects (100 vars) cleanly on next poll!
        self.assertEqual(client._max_vars_per_batch, 116)
        splits_after_first = client.metrics.total_batch_splits
        self.assertGreaterEqual(splits_after_first, 1)

        # Second poll uses learned var counts (50 each) + adapted cap (116) -> 0 new splits!
        res2 = await client.async_get_objects(list(store.keys()))
        self.assertEqual(res2, store)
        self.assertEqual(client.metrics.total_batch_splits, splits_after_first)

    async def test_empty_get_list_returns_empty(self) -> None:
        session = _FakeSession(lambda m, u, d, h: _FakeResponse(200, ""))
        client = TecoApiClient(session, "192.168.1.100")
        self.assertEqual(await client.async_get_list(), [])

    async def test_put_object_nested_and_auth_error(self) -> None:
        captured: dict = {}

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            if "bad" in url or (data and b"bad" in data):
                return _FakeResponse(401, "Unauthorized")
            captured["url"] = url
            captured["body"] = json.loads(data.decode("ascii")) if data else None
            return _FakeResponse(204, "")

        session = _FakeSession(handler)
        client = TecoApiClient(session, "192.168.1.100", "admin", "secret")

        await client.async_put_object("Main.lightHall.apiLightOn", True)
        self.assertTrue(captured["url"].endswith("/TecoApi/PutObject"))
        self.assertEqual(
            captured["body"],
            {"Main": {"lightHall": {"apiLightOn": True}}},
        )

        with self.assertRaises(TecoApiAuthError):
            await client.async_put_object("Main.bad.x", 1)

    async def test_digest_auth_challenge_and_nonce_cache(self) -> None:
        calls = 0

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            nonlocal calls
            calls += 1
            auth_hdr = headers.get("Authorization", "")
            if not auth_hdr.startswith("Digest "):
                return _FakeResponse(
                    401,
                    json.dumps({"error": {"code": "401.023", "message": "Auth"}}),
                    headers={
                        "WWW-Authenticate": 'Digest realm="TecoApi",qop="auth",nonce="abc123",opaque="op99"'
                    },
                )
            self.assertIn('username="admin"', auth_hdr)
            self.assertIn('nonce="abc123"', auth_hdr)
            self.assertIn('opaque="op99"', auth_hdr)
            return _FakeResponse(200, json.dumps({"api": {"version": "TecoApi v1.0.2"}}))

        session = _FakeSession(handler)
        client = TecoApiClient(
            session, "192.168.1.100", "admin", "secret", auth_type="digest"
        )
        info1 = await client.async_get_info()
        self.assertEqual(info1["api"]["version"], "TecoApi v1.0.2")
        self.assertEqual(calls, 2)  # Initial 401 challenge + authenticated retry

        # Second call reuses cached nonce in 1 round-trip!
        info2 = await client.async_get_info()
        self.assertEqual(info2["api"]["version"], "TecoApi v1.0.2")
        self.assertEqual(calls, 3)

    async def test_missing_object_in_batch_isolated_without_failing_valid_objects(self) -> None:
        valid = {"Main.a": {"apiOut": True}, "Main.c": {"apiOut": False}}

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            query = url.split("?", 1)[1]
            req_paths = query.split("&")
            if "Main.deletedObj" in req_paths:
                return _FakeResponse(
                    400,
                    json.dumps(
                        {
                            "error": {
                                "code": "400.005",
                                "message": "Variable 'Main.deletedObj' is not found",
                            }
                        }
                    ),
                )
            tree: dict = {"Main": {}}
            for p in req_paths:
                tree["Main"][p.split(".", 1)[1]] = valid[p]
            return _FakeResponse(200, json.dumps(tree))

        session = _FakeSession(handler)
        client = TecoApiClient(session, "192.168.1.100")
        result = await client.async_get_objects(["Main.a", "Main.deletedObj", "Main.c"])
        self.assertEqual(result["Main.a"], {"apiOut": True})
        self.assertIsNone(result["Main.deletedObj"])
        self.assertEqual(result["Main.c"], {"apiOut": False})

        # Second poll skips quarantined Main.deletedObj with 0 extra splits!
        splits_before = client.metrics.total_batch_splits
        result2 = await client.async_get_objects(["Main.a", "Main.deletedObj", "Main.c"])
        self.assertEqual(result2["Main.a"], {"apiOut": True})
        self.assertIsNone(result2["Main.deletedObj"])
        self.assertEqual(client.metrics.total_batch_splits, splits_before)

    async def test_put_http_200_error_and_set_object_for_arrays(self) -> None:
        from custom_components.tecoapi.api import TecoApiError, TecoApiObjectNotFoundError

        calls: list[tuple[str, str]] = []

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            calls.append((method, url))
            if data and b"badType" in data:
                return _FakeResponse(
                    200,
                    json.dumps(
                        {"error": {"code": "400.015", "message": "Wrong type"}}
                    ),
                )
            if data and b"badJson" in data:
                return _FakeResponse(
                    400,
                    json.dumps(
                        {"error": {"code": "400.009", "message": "JSON syntax error"}}
                    ),
                )
            return _FakeResponse(200, "")

        session = _FakeSession(handler)
        client = TecoApiClient(session, "192.168.1.100")

        # M2: HTTP 200/400 write errors (400.015 / 400.009) raise plain TecoApiError
        # (NOT TecoApiObjectNotFoundError) and never quarantine any read path
        with self.assertRaises(TecoApiError) as cm_type:
            await client.async_put_object("Main.badType", 1.5)
        self.assertNotIsInstance(cm_type.exception, TecoApiObjectNotFoundError)

        with self.assertRaises(TecoApiError) as cm_json:
            await client.async_put_object("Main.badJson", 1)
        self.assertNotIsInstance(cm_json.exception, TecoApiObjectNotFoundError)
        self.assertEqual(client._quarantined_objects, {})

        # Array element write uses GET SetObject per TXV 005 37 p. 31
        await client.async_put_object("Main.arr[2]", 42)
        self.assertEqual(calls[-1][0], "GET")
        self.assertIn("/TecoApi/SetObject?Main.arr[2]=42", calls[-1][1])

        # C1: SetObject string values must NOT be wrapped in JSON double quotes
        await client.async_put_object("Main.arrStr[5]", "hello")
        self.assertIn("/TecoApi/SetObject?Main.arrStr[5]=hello", calls[-1][1])
        self.assertNotIn("%22", calls[-1][1])

        # C2: 2D array writes normalize [0][1] -> [0,1] per TXV 005 37
        await client.async_put_object("Main.mat[0][1]", 3.5)
        self.assertIn("/TecoApi/SetObject?Main.mat[0,1]=3.5", calls[-1][1])

    async def test_500_011_pub_too_big_and_quarantine_recovery(self) -> None:
        fail_500 = True
        missing_recovered = False

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            if "GetList" in url and fail_500:
                return _FakeResponse(
                    500,
                    json.dumps(
                        {"error": {"code": "500.011", "message": "Public file is too big"}}
                    ),
                )
            if "Main.tempMissing" in url and not missing_recovered:
                return _FakeResponse(
                    400,
                    json.dumps(
                        {
                            "error": {
                                "code": "400.005",
                                "message": "Variable 'Main.tempMissing' is not found",
                            }
                        }
                    ),
                )
            requested = set(url.split("?", 1)[1].split("&")) if "?" in url else set()
            main_payload: dict[str, object] = {}
            if "Main.ok" in requested:
                main_payload["ok"] = {"apiOut": False}
            if "Main.tempMissing" in requested:
                main_payload["tempMissing"] = {"apiOut": True}
            return _FakeResponse(200, json.dumps({"Main": main_payload}))

        client = TecoApiClient(_FakeSession(handler), "192.168.1.100")
        with self.assertRaises(TecoApiPubTooBigError):
            await client.async_get_list()

        # Quarantine then expire TTL -> recovers automatically
        client._quarantine_ttl = 0.0
        res1 = await client.async_get_objects(["Main.ok", "Main.tempMissing"])
        self.assertIsNone(res1["Main.tempMissing"])
        missing_recovered = True
        res2 = await client.async_get_objects(["Main.ok", "Main.tempMissing"])
        self.assertEqual(res2["Main.tempMissing"], {"apiOut": True})

    async def test_get_list_struct_array_and_digest_auth_int_and_single_get(self) -> None:
        from custom_components.tecoapi.api import TecoApiConnectionError

        mode = "struct"

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            if "GetList" in url:
                if mode == "struct":
                    return _FakeResponse(
                        200, json.dumps({"Main": {"a": {"apiOut": {}}, "b": {}}})
                    )
                return _FakeResponse(200, json.dumps([{"Main": {"x": {}}}, "scalar"]))
            if "GetObject" in url:
                return _FakeResponse(200, json.dumps({"Main": {"a": {"apiOut": True}}}))
            if "PutObject" in url:
                auth_hdr = headers.get("Authorization", "")
                if not auth_hdr.startswith("Digest "):
                    return _FakeResponse(
                        401,
                        "",
                        headers={
                            "WWW-Authenticate": 'Digest realm="TecoApi",qop="auth-int",nonce="n1"'
                        },
                    )
                self.assertIn("qop=auth-int", auth_hdr)
                return _FakeResponse(204, "")
            return _FakeResponse(500, "err")

        session = _FakeSession(handler)
        client = TecoApiClient(
            session, "192.168.1.100", "u", "p", auth_type="digest"
        )
        self.assertEqual(await client.async_get_list(), ["Main.a.apiOut", "Main.b"])
        mode = "array"
        self.assertEqual(await client.async_get_list(), ["Main.x", "scalar"])
        self.assertEqual(await client.async_get_object("Main.a"), {"apiOut": True})
        await client.async_put_object("Main.a.apiOut", True)

        # Connection error raises TecoApiConnectionError
        def fail_handler(*args):
            raise TimeoutError("boom")

        client2 = TecoApiClient(_FakeSession(fail_handler), "192.168.1.100")
        with self.assertRaises(TecoApiConnectionError):
            await client2.async_get_info()

    async def test_get_manifest_pub_multipage_retry_missing_and_timeout(self) -> None:
        pages = [
            ["Main.lightA.apiOut R B 10 .0 BOOL|", "Main.lightA.apiName R B 12 STRING[48]|", ""],
            ["Main.lightB.apiOut R B 80 .0 BOOL|"],
            ["Main.haManifest.apiType R B 120 STRING[16]|"],
        ]
        state = {"req": 0, "loaded": 0, "lag_once": True}
        puts: list[int] = []

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            if method == "PUT" and data:
                body = json.loads(data.decode("ascii"))
                req = int(body["Main"]["haManifest"]["apiReqPage"])
                puts.append(req)
                state["req"] = req
                # Simulate PLC taking one extra poll on page 1 before apiLoadedPage catches up
                if req == 1 and state["lag_once"]:
                    state["lag_once"] = False
                else:
                    state["loaded"] = req
                return _FakeResponse(204, "")

            if "Main.missing" in url:
                return _FakeResponse(
                    400,
                    json.dumps(
                        {
                            "error": {
                                "code": "400.005",
                                "message": "Variable 'Main.missing' is not found",
                            }
                        }
                    ),
                )
            if "Main.notManifest" in url:
                return _FakeResponse(
                    200, json.dumps({"Main": {"notManifest": {"apiType": "light"}}})
                )
            if "Main.stuckManifest" in url:
                return _FakeResponse(
                    200,
                    json.dumps(
                        {
                            "Main": {
                                "stuckManifest": {
                                    "apiType": "manifest",
                                    "apiTotalPages": 2,
                                    "apiLoadedPage": 0,
                                    "apiChunks": ["p0|"],
                                }
                            }
                        }
                    ),
                )

            # Second poll after lag resolves page 1
            loaded = state["loaded"]
            if state["req"] == 1 and loaded != 1:
                state["loaded"] = 1
            return _FakeResponse(
                200,
                json.dumps(
                    {
                        "Main": {
                            "haManifest": {
                                "apiType": "manifest",
                                "apiTotalPages": len(pages),
                                "apiLoadedPage": loaded,
                                "apiChunks": pages[loaded],
                            }
                        }
                    }
                ),
            )

        client = TecoApiClient(_FakeSession(handler), "192.168.1.100")
        pub = await client.async_get_manifest_pub(
            "Main.haManifest", page_poll_delay=0.0, max_page_retries=5
        )
        self.assertIsNotNone(pub)
        assert pub is not None
        self.assertEqual(
            pub,
            "Main.lightA.apiOut R B 10 .0 BOOL\n"
            "Main.lightA.apiName R B 12 STRING[48]\n"
            "Main.lightB.apiOut R B 80 .0 BOOL\n"
            "Main.haManifest.apiType R B 120 STRING[16]\n",
        )
        # Requested pages 1, 2, then reset back to 0
        self.assertEqual(puts, [1, 2, 0])

        # Missing or non-manifest returns None
        self.assertIsNone(await client.async_get_manifest_pub("Main.missing", page_poll_delay=0.0))
        self.assertIsNone(
            await client.async_get_manifest_pub("Main.notManifest", page_poll_delay=0.0)
        )

        # Stuck manifest (never advances apiLoadedPage) raises TecoApiError
        def stuck_handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            if method == "PUT":
                return _FakeResponse(204, "")
            return _FakeResponse(
                200,
                json.dumps(
                    {
                        "Main": {
                            "stuck": {
                                "apiType": "manifest",
                                "apiTotalPages": 2,
                                "apiLoadedPage": 0,
                                "apiChunks": ["p0|"],
                            }
                        }
                    }
                ),
            )

        stuck_client = TecoApiClient(_FakeSession(stuck_handler), "192.168.1.100")
        with self.assertRaises(TecoApiError):
            await stuck_client.async_get_manifest_pub(
                "Main.stuck", page_poll_delay=0.0, max_page_retries=2
            )

        # H3 & H4: apiError=True raises TecoApiManifestError with FileLib last_err,
        # and excessive apiTotalPages exceeds safety cap
        def err_manifest_handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            if "Main.errManifest" in url:
                return _FakeResponse(
                    200,
                    json.dumps(
                        {
                            "Main": {
                                "errManifest": {
                                    "apiType": "manifest",
                                    "apiTotalPages": 0,
                                    "apiError": True,
                                    "apiLastErr": 2,
                                }
                            }
                        }
                    ),
                )
            return _FakeResponse(
                200,
                json.dumps(
                    {
                        "Main": {
                            "hugeManifest": {
                                "apiType": "manifest",
                                "apiTotalPages": 9999,
                                "apiLoadedPage": 0,
                                "apiChunks": ["x|"],
                            }
                        }
                    }
                ),
            )

        err_client = TecoApiClient(_FakeSession(err_manifest_handler), "192.168.1.100")
        with self.assertRaises(TecoApiManifestError) as err_ctx:
            await err_client.async_get_manifest_pub("Main.errManifest", page_poll_delay=0.0)
        self.assertEqual(err_ctx.exception.last_err, 2)

        with self.assertRaises(TecoApiManifestError):
            await err_client.async_get_manifest_pub(
                "Main.hugeManifest", page_poll_delay=0.0, max_pages=10
            )

    async def test_oversized_single_root_leaf_fetch_and_quarantine(self) -> None:
        """TA-006: 150-var fb_HAJablotron on 128-var CP-1xxx uses leaf fetch; unsplit root quarantines."""
        jablo_fields = {f"apiField{i}": (i % 2 == 0) for i in range(150)}
        jablo_leaves = [f"Main.jablotron.{k}" for k in jablo_fields]
        oversize_413_hits = 0

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            nonlocal oversize_413_hits
            req_paths = url.split("?", 1)[1].split("&")
            total_vars = sum(150 if p in ("Main.jablotron", "Main.hugeRaw") else 1 for p in req_paths)
            if total_vars > 128:
                oversize_413_hits += 1
                return _FakeResponse(
                    413,
                    json.dumps(
                        {
                            "error": {
                                "code": "413.004",
                                "message": "Too many variables (maximum is 128)",
                            }
                        }
                    ),
                )
            tree: dict = {"Main": {}}
            for p in req_paths:
                if p == "Main.lightOk":
                    tree["Main"]["lightOk"] = {"apiOut": True}
                elif p.startswith("Main.jablotron."):
                    field = p.split(".", 2)[2]
                    tree["Main"].setdefault("jablotron", {})[field] = jablo_fields[field]
            return _FakeResponse(200, json.dumps(tree))

        client = TecoApiClient(_FakeSession(handler), "192.168.1.100", max_vars_per_batch=250)
        client.seed_root_leaves({"Main.jablotron": jablo_leaves})

        # First poll: hits 413.004 once for Main.jablotron, falls back to leaf batches, returns all 150 fields
        res1 = await client.async_get_objects(["Main.lightOk", "Main.jablotron"])
        self.assertEqual(res1["Main.lightOk"], {"apiOut": True})
        self.assertEqual(res1["Main.jablotron"], jablo_fields)
        hits_after_first = oversize_413_hits
        self.assertGreaterEqual(hits_after_first, 1)

        # Second poll: Main.jablotron is cached in _leaf_fetch_roots -> 0 new 413.004 round-trips!
        res2 = await client.async_get_objects(["Main.lightOk", "Main.jablotron"])
        self.assertEqual(res2["Main.jablotron"], jablo_fields)
        self.assertEqual(oversize_413_hits, hits_after_first)

        # Without root_leaves: runtime poll quarantines oversized root without failing sibling lightOk
        res3 = await client.async_get_objects(["Main.lightOk", "Main.hugeRaw"])
        self.assertEqual(res3["Main.lightOk"], {"apiOut": True})
        self.assertIsNone(res3["Main.hugeRaw"])
        self.assertIn("Main.hugeRaw", client._quarantined_objects)

        # With propagate_single_oversize=True (Config Flow probe): raises TecoApiTooManyVarsError
        client._quarantined_objects.clear()
        with self.assertRaises(TecoApiTooManyVarsError):
            await client.async_get_objects(["Main.hugeRaw"], propagate_single_oversize=True)

    async def test_write_403_classification_validation_and_cache_bounds(self) -> None:
        """TA-013, TA-016, TA-026: 403 non-auth vs 403.022, scalar write validation, bounded caches."""
        mode = "readonly"

        def handler(method: str, url: str, data: bytes | None, headers: dict) -> _FakeResponse:
            if mode == "unsupported_auth":
                return _FakeResponse(
                    403,
                    json.dumps(
                        {
                            "error": {
                                "code": "403.022",
                                "message": "Unsupported authentication method",
                            }
                        }
                    ),
                )
            return _FakeResponse(
                403,
                json.dumps({"error": {"code": "403.001", "message": "Read-only variable"}}),
            )

        client = TecoApiClient(_FakeSession(handler), "192.168.1.100")

        # TA-016: non-auth 403 on write -> plain TecoApiError (does NOT trigger reauth)
        with self.assertRaises(TecoApiError) as cm_ro:
            await client.async_put_object("Main.ro.apiVal", 1)
        self.assertNotIsInstance(cm_ro.exception, TecoApiAuthError)

        # TA-016: 403.022 -> TecoApiAuthError
        mode = "unsupported_auth"
        with self.assertRaises(TecoApiAuthError):
            await client.async_put_object("Main.ro.apiVal", 1)

        # TA-013: invalid scalar types rejected upfront with ValueError
        for bad_val in (None, [1, 2], {"a": 1}, "Český", "a" * 256):
            with self.assertRaises(ValueError):
                await client.async_put_object("Main.x.apiVal", bad_val)
            with self.assertRaises(ValueError):
                await client.async_put_object("Main.arr[0]", bad_val)

        # TA-026: _learned_var_counts and _quarantined_objects stay bounded
        for i in range(_MAX_TRACKED_PATHS + 50):
            client._record_var_count(f"Main.o{i}", 1)
            client._quarantine_path(f"Main.q{i}")
        self.assertLessEqual(len(client._learned_var_counts), _MAX_TRACKED_PATHS)
        self.assertLessEqual(len(client._quarantined_objects), _MAX_TRACKED_PATHS)


if __name__ == "__main__":
    unittest.main()
