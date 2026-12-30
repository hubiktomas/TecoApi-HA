"""Config, Reconfigure, Reauth, and Options flows for TecoApi.

Copyright (C) 2026 Tomas Hubik
SPDX-License-Identifier: AGPL-3.0-only
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    BooleanSelector,
    FileSelector,
    FileSelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    TecoApiAuthError,
    TecoApiClient,
    TecoApiConnectionError,
    TecoApiError,
    TecoApiManifestError,
    TecoApiPubTooBigError,
    TecoApiTooManyVarsError,
    normalize_resource_url,
)
from .const import (
    API_TYPE_MANIFEST,
    AUTH_TYPE_BASIC,
    AUTH_TYPE_DIGEST,
    CONF_AUTH_TYPE,
    CONF_DISCOVERY_SOURCE,
    CONF_ENABLE_BUTTON_TRIGGERS,
    CONF_ENABLE_BUTTONS,
    CONF_FAST_SCAN_INTERVAL,
    CONF_INVERT_COVER_POSITION,
    CONF_INVERT_WATER_VALVE_POSITION,
    CONF_MANIFEST_PATH,
    CONF_MAX_VARS_PER_BATCH,
    CONF_OBJECT_LEAVES,
    CONF_OBJECT_ROOTS,
    CONF_OBJECT_VAR_COUNTS,
    CONF_PUB_FILE,
    CONF_PUB_TEXT,
    CONF_RESOURCE,
    CONF_SLOW_SCAN_INTERVAL,
    CONF_TIMEOUT,
    CONF_VERIFY_SSL,
    DEFAULT_AUTH_TYPE,
    DEFAULT_ENABLE_BUTTON_TRIGGERS,
    DEFAULT_ENABLE_BUTTONS,
    DEFAULT_FAST_SCAN_INTERVAL,
    DEFAULT_INVERT_COVER_POSITION,
    DEFAULT_INVERT_WATER_VALVE_POSITION,
    DEFAULT_MANIFEST_PATH,
    DEFAULT_MAX_VARS_PER_BATCH,
    DEFAULT_SLOW_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    DEFAULT_VERIFY_SSL,
    DISCOVERY_SOURCE_GETLIST,
    DISCOVERY_SOURCE_MANIFEST,
    DISCOVERY_SOURCE_MANUAL,
    DISCOVERY_SOURCE_PUB_FILE,
    DOMAIN,
    LEGACY_DEFAULT_AUTH_TYPE,
    LEGACY_DEFAULT_VERIFY_SSL,
)
from .discovery import (
    group_leaf_paths,
    looks_like_pub_file,
    parse_manual_object_list,
    parse_tecoapi_pub_with_leaves,
)

_LOGGER = logging.getLogger(__name__)
_OVERSIZED_ROOT_LEAF_THRESHOLD = 100  # Persist leaf maps in entry.data only for large structs (e.g. 150-var Jablotron on CP-1xxx)


def _select_oversized_leaves(root_leaves: Mapping[str, list[str]]) -> dict[str, list[str]]:
    """Return leaf lists only for roots exceeding CP-1xxx batch sizing."""
    return {
        k: v
        for k, v in root_leaves.items()
        if len(v) > _OVERSIZED_ROOT_LEAF_THRESHOLD
    }


def _read_uploaded_pub_text(hass: HomeAssistant, file_id: str) -> str:
    """Read an uploaded TecoApi.pub file, decoding UTF-8 or Windows-1250 cleanly."""
    with process_uploaded_file(hass, file_id) as file_path:
        raw = Path(file_path).read_bytes()
    for encoding in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_manifest_roots(
    pub_content: str, manifest_path: str
) -> tuple[list[str], dict[str, int], dict[str, list[str]]]:
    """Parse TecoApi.pub text from fb_HAManifest and exclude the manifest block itself."""
    roots, var_counts, root_leaves = parse_tecoapi_pub_with_leaves(pub_content)
    prefix = f"{manifest_path}."
    filtered_roots = [
        r for r in roots if r != manifest_path and not r.startswith(prefix)
    ]
    allowed = set(filtered_roots)
    filtered_counts = {k: v for k, v in var_counts.items() if k in allowed}
    filtered_leaves = {k: v for k, v in root_leaves.items() if k in allowed}
    return filtered_roots, filtered_counts, filtered_leaves


def _is_manifest_object(value: Any) -> bool:
    """Return True if a probed PLC object is an fb_HAManifest block."""
    return (
        isinstance(value, Mapping)
        and str(value.get("apiType", "")).strip().lower() == API_TYPE_MANIFEST
    )


async def _async_validate_connection(
    hass: HomeAssistant,
    resource: str,
    username: str | None,
    password: str | None,
    verify_ssl: bool,
    request_timeout: float,
    auth_type: str = DEFAULT_AUTH_TYPE,
    manifest_path: str = DEFAULT_MANIFEST_PATH,
    diag: dict[str, str] | None = None,
    *,
    validate_only: bool = False,
) -> tuple[str, dict[str, Any], list[str], str | None]:
    """Validate PLC connection via GetInfo, and optionally probe GetList / fb_HAManifest."""
    normalized = normalize_resource_url(resource)
    session = async_get_clientsession(hass, verify_ssl=verify_ssl)
    client = TecoApiClient(
        session,
        normalized,
        username=username,
        password=password,
        auth_type=auth_type,
        timeout=request_timeout,
    )
    info = await client.async_get_info()
    if validate_only:
        return normalized, info, [], None

    try:
        listed = await client.async_get_list()
    except (TecoApiAuthError, TecoApiPubTooBigError):
        raise
    except TecoApiError:
        listed = []

    manifest_pub: str | None = None
    if not listed and manifest_path:
        try:
            manifest_pub = await client.async_get_manifest_pub(manifest_path)
        except (TecoApiAuthError, TecoApiPubTooBigError):
            raise
        except TecoApiManifestError as err:
            _LOGGER.warning("PLC manifest block at '%s' reported an error: %s", manifest_path, err)
            if diag is not None:
                diag["manifest_error"] = str(err)
            manifest_pub = None
        except TecoApiError as err:
            _LOGGER.debug("PLC manifest probe at '%s' skipped: %s", manifest_path, err)
            manifest_pub = None

    return normalized, info, listed, manifest_pub


def _plc_title_and_unique_id(
    resource: str, plc_info: Mapping[str, Any]
) -> tuple[str, str]:
    """Derive a human-readable title and stable unique_id from GetInfo."""
    plc = plc_info.get("plc", {}) if isinstance(plc_info, Mapping) else {}
    plc_type = str(plc.get("type") or "Foxtrot").strip()
    prog = plc.get("userProg", {}) if isinstance(plc, Mapping) else {}
    prog_name = str(prog.get("name") or "").strip().split(" ")[0]
    title = f"Tecomat {plc_type} ({prog_name})" if prog_name else f"Tecomat {plc_type}"

    raw_mac = str(plc.get("mac") or "").strip()
    mac = format_mac(raw_mac) if raw_mac else ""
    serial = str(plc.get("serialNumber") or "").strip().lower()
    unique_id = mac or serial or resource.lower()
    return title, unique_id


class TecoApiConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for TecoApi."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize flow state."""
        self._conn_data: dict[str, Any] = {}
        self._plc_info: dict[str, Any] = {}
        self._title: str = "Tecomat PLC"
        self._manifest_error: str | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> TecoApiOptionsFlow:
        """Return the options flow handler."""
        return TecoApiOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 1: PLC URL/IP and credentials."""
        errors: dict[str, str] = {}

        if user_input is not None:
            resource = user_input[CONF_RESOURCE]
            username = user_input.get(CONF_USERNAME, "")
            password = user_input.get(CONF_PASSWORD, "")
            auth_type = user_input.get(CONF_AUTH_TYPE, DEFAULT_AUTH_TYPE)
            verify_ssl = user_input.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
            timeout = float(user_input.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))

            diag: dict[str, str] = {}
            try:
                normalized, info, listed, manifest_pub = await _async_validate_connection(
                    self.hass,
                    resource,
                    username,
                    password,
                    verify_ssl,
                    timeout,
                    auth_type,
                    diag=diag,
                )
            except ValueError:
                errors["base"] = "invalid_url"
            except TecoApiAuthError:
                errors["base"] = "invalid_auth"
            except TecoApiPubTooBigError:
                errors["base"] = "pub_file_too_big"
            except TecoApiConnectionError:
                errors["base"] = "cannot_connect"
            except TecoApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during TecoApi setup")
                errors["base"] = "unknown"
            else:
                self._manifest_error = diag.get("manifest_error")
                title, unique_id = _plc_title_and_unique_id(normalized, info)
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()

                self._conn_data = {
                    CONF_RESOURCE: normalized,
                    CONF_USERNAME: username,
                    CONF_PASSWORD: password,
                    CONF_AUTH_TYPE: auth_type,
                    CONF_VERIFY_SSL: verify_ssl,
                    CONF_TIMEOUT: timeout,
                }
                self._plc_info = info
                self._title = title

                if listed:
                    roots, var_counts = group_leaf_paths(listed)
                    return self.async_create_entry(
                        title=title,
                        data={
                            **self._conn_data,
                            CONF_OBJECT_ROOTS: roots,
                            CONF_OBJECT_VAR_COUNTS: var_counts,
                            CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_GETLIST,
                        },
                    )

                if manifest_pub:
                    roots, var_counts, root_leaves = _parse_manifest_roots(
                        manifest_pub, DEFAULT_MANIFEST_PATH
                    )
                    if roots:
                        entry_data = {
                            **self._conn_data,
                            CONF_OBJECT_ROOTS: roots,
                            CONF_OBJECT_VAR_COUNTS: var_counts,
                            CONF_DISCOVERY_SOURCE: DISCOVERY_SOURCE_MANIFEST,
                            CONF_MANIFEST_PATH: DEFAULT_MANIFEST_PATH,
                        }
                        oversized = _select_oversized_leaves(root_leaves)
                        if oversized:
                            entry_data[CONF_OBJECT_LEAVES] = oversized
                        return self.async_create_entry(
                            title=title,
                            data=entry_data,
                        )

                # GetList returned empty and no Main.haManifest block was found
                return await self.async_step_objects()

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_RESOURCE,
                    default=(user_input or {}).get(CONF_RESOURCE, ""),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_USERNAME,
                    default=(user_input or {}).get(CONF_USERNAME, ""),
                ): TextSelector(),
                vol.Optional(
                    CONF_PASSWORD,
                    default=(user_input or {}).get(CONF_PASSWORD, ""),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                vol.Optional(
                    CONF_AUTH_TYPE,
                    default=(user_input or {}).get(CONF_AUTH_TYPE, DEFAULT_AUTH_TYPE),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=[AUTH_TYPE_BASIC, AUTH_TYPE_DIGEST],
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="auth_type",
                    )
                ),
                vol.Optional(
                    CONF_VERIFY_SSL,
                    default=(user_input or {}).get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
                ): BooleanSelector(),
                vol.Optional(
                    CONF_TIMEOUT,
                    default=(user_input or {}).get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=30, step=0.5, mode=NumberSelectorMode.BOX
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_objects(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Step 2 (when GetList is empty): Upload TecoApi.pub or provide object paths."""
        errors: dict[str, str] = {}

        if user_input is not None:
            roots: list[str] = []
            var_counts: dict[str, int] = {}
            root_leaves: dict[str, list[str]] = {}
            source = DISCOVERY_SOURCE_MANUAL

            file_id = user_input.get(CONF_PUB_FILE)
            raw_text = (user_input.get(CONF_PUB_TEXT) or "").strip()

            if file_id:
                try:
                    pub_content = await self.hass.async_add_executor_job(
                        _read_uploaded_pub_text, self.hass, file_id
                    )
                    roots, var_counts, root_leaves = parse_tecoapi_pub_with_leaves(
                        pub_content
                    )
                    source = DISCOVERY_SOURCE_PUB_FILE
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("Failed reading uploaded TecoApi.pub file")
                    errors["base"] = "invalid_pub_file"
            elif raw_text:
                if looks_like_pub_file(raw_text):
                    roots, var_counts, root_leaves = parse_tecoapi_pub_with_leaves(
                        raw_text
                    )
                    source = DISCOVERY_SOURCE_PUB_FILE
                else:
                    roots, var_counts = parse_manual_object_list(raw_text)
                    source = DISCOVERY_SOURCE_MANUAL
            else:
                errors["base"] = "no_objects"

            if not errors and not roots:
                errors["base"] = "no_objects"

            manifest_path: str | None = None
            if not errors:
                # Probe a small sample against the live PLC to confirm validity
                sample = roots[:3]
                try:
                    session = async_get_clientsession(
                        self.hass, verify_ssl=self._conn_data[CONF_VERIFY_SSL]
                    )
                    client = TecoApiClient(
                        session,
                        self._conn_data[CONF_RESOURCE],
                        username=self._conn_data.get(CONF_USERNAME),
                        password=self._conn_data.get(CONF_PASSWORD),
                        auth_type=self._conn_data.get(CONF_AUTH_TYPE, DEFAULT_AUTH_TYPE),
                        timeout=self._conn_data[CONF_TIMEOUT],
                    )
                    if root_leaves:
                        client.seed_root_leaves(root_leaves)
                    probed = await client.async_get_objects(
                        sample, var_counts, propagate_single_oversize=True
                    )
                    if not any(v is not None for v in probed.values()):
                        errors["base"] = "objects_not_found"
                    elif (
                        source == DISCOVERY_SOURCE_MANUAL
                        and len(roots) == 1
                        and _is_manifest_object(probed.get(roots[0]))
                    ):
                        custom_path = roots[0]
                        manifest_pub = await client.async_get_manifest_pub(custom_path)
                        if manifest_pub:
                            m_roots, m_counts, m_leaves = _parse_manifest_roots(
                                manifest_pub, custom_path
                            )
                            if m_roots:
                                roots = m_roots
                                var_counts = m_counts
                                root_leaves = m_leaves
                                source = DISCOVERY_SOURCE_MANIFEST
                                manifest_path = custom_path
                            else:
                                errors["base"] = "no_objects"
                        else:
                            errors["base"] = "no_objects"
                except TecoApiAuthError:
                    errors["base"] = "invalid_auth"
                except TecoApiPubTooBigError:
                    errors["base"] = "pub_file_too_big"
                except TecoApiTooManyVarsError:
                    errors["base"] = "object_too_large"
                except TecoApiManifestError as err:
                    self._manifest_error = str(err)
                    errors["base"] = "manifest_read_error"
                except TecoApiError:
                    errors["base"] = "cannot_connect"

            if not errors:
                entry_data: dict[str, Any] = {
                    **self._conn_data,
                    CONF_OBJECT_ROOTS: roots,
                    CONF_OBJECT_VAR_COUNTS: var_counts,
                    CONF_DISCOVERY_SOURCE: source,
                }
                oversized = _select_oversized_leaves(root_leaves)
                if oversized:
                    entry_data[CONF_OBJECT_LEAVES] = oversized
                if manifest_path:
                    entry_data[CONF_MANIFEST_PATH] = manifest_path
                return self.async_create_entry(
                    title=self._title,
                    data=entry_data,
                )

        schema = vol.Schema(
            {
                vol.Optional(CONF_PUB_FILE): FileSelector(
                    FileSelectorConfig(accept=".pub,.txt")
                ),
                vol.Optional(
                    CONF_PUB_TEXT,
                    default=(user_input or {}).get(CONF_PUB_TEXT, ""),
                ): TextSelector(TextSelectorConfig(multiline=True)),
            }
        )

        if self._manifest_error:
            discovery_hint = (
                f"{self._manifest_error}. Check Mosaic Project Manager (Export files & "
                "Send files to PLC enabled) and inspect Main.haManifest.lastErr in Mosaic Watch, "
                "or upload SendRoot/TecoApi.pub manually below."
            )
        else:
            discovery_hint = (
                "GetList returned empty (normal on CP-2000 with >512 PUBLIC_API variables) "
                "and no Main.haManifest block was found. Tip: for automatic password-protected "
                "sync after every PLC compile, add fb_HAManifest.ST (`haManifest : fb_HAManifest; "
                "haManifest();`) to prgMain.ST — or upload SendRoot/TecoApi.pub / enter a custom "
                "manifest or object path below."
            )

        return self.async_show_form(
            step_id="objects",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "plc_name": self._title,
                "discovery_hint": discovery_hint,
            },
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle re-authentication when PLC credentials change."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Prompt user for updated credentials."""
        errors: dict[str, str] = {}
        reauth_entry = self._get_reauth_entry()

        if user_input is not None:
            try:
                await _async_validate_connection(
                    self.hass,
                    reauth_entry.data[CONF_RESOURCE],
                    user_input.get(CONF_USERNAME, ""),
                    user_input.get(CONF_PASSWORD, ""),
                    reauth_entry.data.get(CONF_VERIFY_SSL, LEGACY_DEFAULT_VERIFY_SSL),
                    float(reauth_entry.data.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)),
                    reauth_entry.data.get(CONF_AUTH_TYPE, LEGACY_DEFAULT_AUTH_TYPE),
                    validate_only=True,
                )
            except TecoApiAuthError:
                errors["base"] = "invalid_auth"
            except TecoApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during TecoApi re-authentication")
                errors["base"] = "unknown"
            else:
                self.hass.config_entries.async_update_entry(
                    reauth_entry,
                    data={
                        **reauth_entry.data,
                        CONF_USERNAME: user_input.get(CONF_USERNAME, ""),
                        CONF_PASSWORD: user_input.get(CONF_PASSWORD, ""),
                    },
                )
                if not getattr(reauth_entry, "update_listeners", None):
                    self.hass.config_entries.async_schedule_reload(reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        schema = vol.Schema(
            {
                vol.Optional(
                    CONF_USERNAME,
                    default=reauth_entry.data.get(CONF_USERNAME, ""),
                ): TextSelector(),
                vol.Optional(CONF_PASSWORD, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Allow changing PLC URL, credentials, or re-uploading TecoApi.pub."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()

        if user_input is not None:
            resource = user_input[CONF_RESOURCE]
            username = user_input.get(CONF_USERNAME, "")
            password = user_input.get(CONF_PASSWORD)
            if not password:
                password = entry.data.get(CONF_PASSWORD, "")
            auth_type = user_input.get(
                CONF_AUTH_TYPE,
                entry.data.get(CONF_AUTH_TYPE, LEGACY_DEFAULT_AUTH_TYPE),
            )
            verify_ssl = user_input.get(
                CONF_VERIFY_SSL,
                entry.data.get(CONF_VERIFY_SSL, LEGACY_DEFAULT_VERIFY_SSL),
            )
            timeout = float(user_input.get(CONF_TIMEOUT, DEFAULT_TIMEOUT))

            existing_manifest_path = str(
                entry.data.get(CONF_MANIFEST_PATH) or DEFAULT_MANIFEST_PATH
            )
            try:
                normalized, info, listed, manifest_pub = await _async_validate_connection(
                    self.hass,
                    resource,
                    username,
                    password,
                    verify_ssl,
                    timeout,
                    auth_type,
                    manifest_path=existing_manifest_path,
                )
            except ValueError:
                errors["base"] = "invalid_url"
            except TecoApiAuthError:
                errors["base"] = "invalid_auth"
            except TecoApiPubTooBigError:
                errors["base"] = "pub_file_too_big"
            except TecoApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during TecoApi reconfigure")
                errors["base"] = "unknown"

            updates: dict[str, Any] = {}
            probe_leaves: dict[str, list[str]] = {}
            if not errors:
                _title, unique_id = _plc_title_and_unique_id(normalized, info)
                # Preserve entity IDs when changing PLC IP on entries whose unique_id fell back to URL
                if not (entry.unique_id and "://" in entry.unique_id):
                    await self.async_set_unique_id(unique_id)
                    self._abort_if_unique_id_mismatch(reason="wrong_device")

                updates = {
                    CONF_RESOURCE: normalized,
                    CONF_USERNAME: username,
                    CONF_PASSWORD: password,
                    CONF_AUTH_TYPE: auth_type,
                    CONF_VERIFY_SSL: verify_ssl,
                    CONF_TIMEOUT: timeout,
                }

                file_id = user_input.get(CONF_PUB_FILE)
                raw_text = (user_input.get(CONF_PUB_TEXT) or "").strip()

                if file_id:
                    try:
                        pub_content = await self.hass.async_add_executor_job(
                            _read_uploaded_pub_text, self.hass, file_id
                        )
                        roots, var_counts, probe_leaves = (
                            parse_tecoapi_pub_with_leaves(pub_content)
                        )
                        if not roots:
                            errors["base"] = "no_objects"
                        else:
                            updates[CONF_OBJECT_ROOTS] = roots
                            updates[CONF_OBJECT_VAR_COUNTS] = var_counts
                            updates[CONF_OBJECT_LEAVES] = _select_oversized_leaves(
                                probe_leaves
                            )
                            updates[CONF_DISCOVERY_SOURCE] = DISCOVERY_SOURCE_PUB_FILE
                    except Exception:  # noqa: BLE001
                        _LOGGER.exception("Failed reading uploaded TecoApi.pub file")
                        errors["base"] = "invalid_pub_file"
                elif raw_text:
                    if looks_like_pub_file(raw_text):
                        roots, var_counts, probe_leaves = (
                            parse_tecoapi_pub_with_leaves(raw_text)
                        )
                        src = DISCOVERY_SOURCE_PUB_FILE
                    else:
                        roots, var_counts = parse_manual_object_list(raw_text)
                        src = DISCOVERY_SOURCE_MANUAL
                    if not roots:
                        errors["base"] = "no_objects"
                    else:
                        updates[CONF_OBJECT_ROOTS] = roots
                        updates[CONF_OBJECT_VAR_COUNTS] = var_counts
                        updates[CONF_OBJECT_LEAVES] = _select_oversized_leaves(
                            probe_leaves
                        )
                        updates[CONF_DISCOVERY_SOURCE] = src
                elif listed:
                    roots, var_counts = group_leaf_paths(listed)
                    updates[CONF_OBJECT_ROOTS] = roots
                    updates[CONF_OBJECT_VAR_COUNTS] = var_counts
                    updates[CONF_OBJECT_LEAVES] = {}
                    updates[CONF_DISCOVERY_SOURCE] = DISCOVERY_SOURCE_GETLIST
                elif manifest_pub:
                    roots, var_counts, probe_leaves = _parse_manifest_roots(
                        manifest_pub, existing_manifest_path
                    )
                    if roots:
                        updates[CONF_OBJECT_ROOTS] = roots
                        updates[CONF_OBJECT_VAR_COUNTS] = var_counts
                        updates[CONF_OBJECT_LEAVES] = _select_oversized_leaves(
                            probe_leaves
                        )
                        updates[CONF_DISCOVERY_SOURCE] = DISCOVERY_SOURCE_MANIFEST
                        updates[CONF_MANIFEST_PATH] = existing_manifest_path

                if not errors and CONF_OBJECT_ROOTS in updates:
                    sample = updates[CONF_OBJECT_ROOTS][:3]
                    try:
                        session = async_get_clientsession(
                            self.hass, verify_ssl=verify_ssl
                        )
                        client = TecoApiClient(
                            session,
                            normalized,
                            username=username,
                            password=password,
                            auth_type=auth_type,
                            timeout=timeout,
                        )
                        if probe_leaves:
                            client.seed_root_leaves(probe_leaves)
                        probed = await client.async_get_objects(
                            sample,
                            updates.get(CONF_OBJECT_VAR_COUNTS),
                            propagate_single_oversize=True,
                        )
                        if not any(v is not None for v in probed.values()):
                            errors["base"] = "objects_not_found"
                        elif (
                            updates.get(CONF_DISCOVERY_SOURCE) == DISCOVERY_SOURCE_MANUAL
                            and len(updates[CONF_OBJECT_ROOTS]) == 1
                            and _is_manifest_object(
                                probed.get(updates[CONF_OBJECT_ROOTS][0])
                            )
                        ):
                            custom_path = updates[CONF_OBJECT_ROOTS][0]
                            custom_pub = await client.async_get_manifest_pub(custom_path)
                            if custom_pub:
                                m_roots, m_counts, m_leaves = _parse_manifest_roots(
                                    custom_pub, custom_path
                                )
                                if m_roots:
                                    updates[CONF_OBJECT_ROOTS] = m_roots
                                    updates[CONF_OBJECT_VAR_COUNTS] = m_counts
                                    updates[CONF_OBJECT_LEAVES] = (
                                        _select_oversized_leaves(m_leaves)
                                    )
                                    updates[CONF_DISCOVERY_SOURCE] = (
                                        DISCOVERY_SOURCE_MANIFEST
                                    )
                                    updates[CONF_MANIFEST_PATH] = custom_path
                                else:
                                    errors["base"] = "no_objects"
                            else:
                                errors["base"] = "no_objects"
                    except TecoApiAuthError:
                        errors["base"] = "invalid_auth"
                    except TecoApiPubTooBigError:
                        errors["base"] = "pub_file_too_big"
                    except TecoApiTooManyVarsError:
                        errors["base"] = "object_too_large"
                    except TecoApiManifestError:
                        errors["base"] = "manifest_read_error"
                    except TecoApiError:
                        errors["base"] = "cannot_connect"

            if not errors:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, **updates}
                )
                if not getattr(entry, "update_listeners", None):
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")

        defaults = user_input or entry.data
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_RESOURCE,
                    default=defaults.get(CONF_RESOURCE, ""),
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_USERNAME,
                    default=defaults.get(CONF_USERNAME, ""),
                ): TextSelector(),
                vol.Optional(CONF_PASSWORD, default=""): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(
                    CONF_AUTH_TYPE,
                    default=defaults.get(CONF_AUTH_TYPE, LEGACY_DEFAULT_AUTH_TYPE),
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=[AUTH_TYPE_BASIC, AUTH_TYPE_DIGEST],
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="auth_type",
                    )
                ),
                vol.Optional(
                    CONF_VERIFY_SSL,
                    default=defaults.get(CONF_VERIFY_SSL, LEGACY_DEFAULT_VERIFY_SSL),
                ): BooleanSelector(),
                vol.Optional(
                    CONF_TIMEOUT,
                    default=defaults.get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1, max=30, step=0.5, mode=NumberSelectorMode.BOX
                    )
                ),
                vol.Optional(CONF_PUB_FILE): FileSelector(
                    FileSelectorConfig(accept=".pub,.txt")
                ),
                vol.Optional(
                    CONF_PUB_TEXT,
                    default=(user_input or {}).get(CONF_PUB_TEXT, ""),
                ): TextSelector(TextSelectorConfig(multiline=True)),
            }
        )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=schema,
            errors=errors,
        )


class TecoApiOptionsFlow(OptionsFlow):
    """Handle TecoApi options in the Home Assistant UI."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Configure polling intervals, batching, button discovery, and cover polarity."""
        if user_input is not None:
            cleaned = dict(user_input)
            for int_key in (
                CONF_FAST_SCAN_INTERVAL,
                CONF_SLOW_SCAN_INTERVAL,
                CONF_MAX_VARS_PER_BATCH,
            ):
                if int_key in cleaned:
                    cleaned[int_key] = int(cleaned[int_key])
            return self.async_create_entry(title="", data=cleaned)

        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_FAST_SCAN_INTERVAL,
                    default=opts.get(
                        CONF_FAST_SCAN_INTERVAL, DEFAULT_FAST_SCAN_INTERVAL
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=60,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_SLOW_SCAN_INTERVAL,
                    default=opts.get(
                        CONF_SLOW_SCAN_INTERVAL, DEFAULT_SLOW_SCAN_INTERVAL
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=5,
                        max=300,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_MAX_VARS_PER_BATCH,
                    default=opts.get(
                        CONF_MAX_VARS_PER_BATCH, DEFAULT_MAX_VARS_PER_BATCH
                    ),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=50,
                        max=512,
                        step=10,
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_ENABLE_BUTTONS,
                    default=opts.get(CONF_ENABLE_BUTTONS, DEFAULT_ENABLE_BUTTONS),
                ): BooleanSelector(),
                vol.Required(
                    CONF_ENABLE_BUTTON_TRIGGERS,
                    default=opts.get(
                        CONF_ENABLE_BUTTON_TRIGGERS, DEFAULT_ENABLE_BUTTON_TRIGGERS
                    ),
                ): BooleanSelector(),
                vol.Required(
                    CONF_INVERT_COVER_POSITION,
                    default=opts.get(
                        CONF_INVERT_COVER_POSITION, DEFAULT_INVERT_COVER_POSITION
                    ),
                ): BooleanSelector(),
                vol.Required(
                    CONF_INVERT_WATER_VALVE_POSITION,
                    default=opts.get(
                        CONF_INVERT_WATER_VALVE_POSITION,
                        DEFAULT_INVERT_WATER_VALVE_POSITION,
                    ),
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
