"""A system proxy record left by an earlier capture no longer blocks every start.

Up to 0.1.10, in Windows system proxy mode: the service exited without
restoring Windows while Windows pointed at Tesseract, so the record of the
setting to restore (runtime-state.json) stayed behind.  Before the next launch
the Windows proxy was switched off.  From then on each launch's startup
recovery answered not_owned/proxy_taken_over and kept the record, and each
start's capture step refused to write, because Windows showed neither the
record's target nor its original.  The start then failed with "Windows system
proxy did not retain the Tesseract target" (DATA_PLANE_FAILED, the service
read "starting" until stopped), through every restart of the app.

A capture over such a record now takes the switched-off setting as the one to
restore at stop, as a capture without a record does.  Another client's live
proxy (enabled, another server) is still never overwritten while a record is
pending, and startup recovery still writes neither.

Fakes only: the registry and file system of test_bridge_p2_29.
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import asdict, replace

import pytest

from system_proxy import ProxySettings, SystemProxyManager
from tests.test_bridge_p2_29 import ORIGINAL, OTHER, TARGET, env, pending, recover  # noqa: F401  (env: fixture)


SWITCHED_OFF = {
    # Windows Settings > Proxy switched off: the server text stays ours.
    "settings_toggle": replace(TARGET, enabled=False),
    # Another client switched its own proxy off (on exit, or from its menu).
    "other_client_off": ProxySettings(False, "127.0.0.1:7897", "other-bypass"),
    # Cleared outright, as restore_proxy.bat leaves it.
    "cleared": ProxySettings(False, "", ""),
}
LOGGER = "tests.system_proxy_stale_record"


def _exited_with_target_applied(env):
    """An earlier process captured Windows and never restored it."""

    assert env.manager.enable_transaction(env.store)["state"] == "applied"
    assert env.registry.current == TARGET
    entry = env.store.load_proxy_journal()["system_proxy"]
    assert entry["original"] == asdict(ORIGINAL)
    assert entry["phase"] == "applied"
    return entry


def _next_process_manager(env):
    """The manager a later process builds once its startup recovery has run."""

    return SystemProxyManager(
        {"bypass": ["localhost"]}, backend=env.registry, platform_name="windows",
    )


def _runtime(env, manager):
    from desktop_runtime import DesktopRuntime

    runtime = object.__new__(DesktopRuntime)
    runtime.system_proxy = manager
    runtime.runtime_state = env.store
    runtime.stop_event = threading.Event()
    runtime.network_mode = "system_proxy"
    runtime.logger = logging.getLogger(LOGGER)
    return runtime


@pytest.mark.parametrize(
    "switched_off", list(SWITCHED_OFF.values()), ids=list(SWITCHED_OFF),
)
def test_a_start_over_a_record_whose_proxy_was_switched_off_captures_windows(
    env, switched_off,
):
    stale = _exited_with_target_applied(env)
    env.registry.current = switched_off

    # The next launch's startup recovery: not ours to write, record kept.
    assert recover(env)["state"] == "not_owned"
    assert env.registry.current == switched_off
    assert env.store.load_proxy_journal()["system_proxy"] == stale

    later = _next_process_manager(env)
    writes = len(env.registry.writes)
    result = later.enable_transaction(env.store)

    assert result["state"] == "applied", result
    assert result["stale_record_replaced"] is True
    assert env.registry.current == TARGET
    assert len(env.registry.writes) == writes + 1
    entry = env.store.load_proxy_journal()["system_proxy"]
    assert entry["original"] == asdict(switched_off)
    assert entry["owner"] == later._owner
    assert entry["owner"] != stale["owner"]
    assert entry["phase"] == "applied"

    # Stop hands back what Windows showed right before this start.
    assert later.restore_transaction(env.store)["state"] == "restored"
    assert env.registry.current == switched_off
    assert not pending(env)


def test_a_client_that_took_over_and_then_switched_off_no_longer_blocks_a_capture(env):
    assert env.manager.enable_transaction(env.store)["state"] == "applied"
    env.registry.current = OTHER  # another client takes over during the run
    refused = env.manager.enable_transaction(env.store)
    assert (refused["state"], refused["error_code"]) == ("not_owned", "proxy_taken_over")
    assert refused["stale_record_replaced"] is False
    assert env.manager.restore_transaction(env.store)["state"] == "not_owned"
    assert pending(env)

    switched_off = replace(OTHER, enabled=False)  # ... and later switches it off
    env.registry.current = switched_off
    result = env.manager.enable_transaction(env.store)

    assert result["state"] == "applied", result
    assert result["stale_record_replaced"] is True
    assert env.registry.current == TARGET
    assert env.manager.restore_transaction(env.store)["state"] == "restored"
    assert env.registry.current == switched_off
    assert not pending(env)


@pytest.mark.parametrize(
    "live", [OTHER, replace(ORIGINAL, enabled=True)],
    ids=["other_client", "recorded_server_switched_on"],
)
def test_a_live_proxy_that_is_not_ours_still_blocks_the_capture(env, live):
    _exited_with_target_applied(env)
    env.registry.current = live
    assert recover(env)["state"] == "not_owned"
    raw = env.store.path.read_bytes()
    writes = len(env.registry.writes)

    result = _next_process_manager(env).enable_transaction(env.store)

    assert (result["state"], result["error_code"]) == ("not_owned", "proxy_taken_over")
    assert result["stale_record_replaced"] is False
    assert env.registry.current == live
    assert len(env.registry.writes) == writes
    assert env.store.path.read_bytes() == raw


def test_windows_back_at_the_recorded_original_keeps_the_record(env):
    stale = _exited_with_target_applied(env)
    env.registry.current = ORIGINAL  # a store whose startup recovery did not run

    result = _next_process_manager(env).enable_transaction(env.store)

    assert result["state"] == "applied", result
    assert result["stale_record_replaced"] is False
    entry = env.store.load_proxy_journal()["system_proxy"]
    assert entry["original"] == stale["original"]
    assert entry["owner"] == stale["owner"]


def test_a_record_replaced_during_the_capture_is_kept_and_windows_untouched(env):
    _exited_with_target_applied(env)
    switched_off = SWITCHED_OFF["settings_toggle"]
    env.registry.current = switched_off
    later = _next_process_manager(env)
    payload = env.store.load_proxy_journal()
    payload["system_proxy"]["owner"] = "tesseract:another-transaction"
    swapped = json.dumps(payload).encode()

    def swap(event):
        if event == "fsync":
            env.fs.files[str(env.store.path)] = swapped

    env.fs.hook = swap
    writes = len(env.registry.writes)

    result = later.enable_transaction(env.store)

    assert (result["state"], result["error_code"]) == ("failed", "journal_changed")
    assert env.store.path.read_bytes() == swapped
    assert len(env.registry.writes) == writes
    assert env.registry.current == switched_off


def test_the_start_capture_step_succeeds_over_the_field_state(env, caplog):
    _exited_with_target_applied(env)
    env.registry.current = SWITCHED_OFF["settings_toggle"]
    assert recover(env)["state"] == "not_owned"
    runtime = _runtime(env, _next_process_manager(env))

    with caplog.at_level(logging.WARNING, logger=LOGGER):
        runtime._apply_system_proxy_capture_after_core_start(runner=None)

    assert runtime.system_proxy.is_target_active()
    assert env.registry.current == TARGET
    assert "Replaced a system proxy record left by an earlier capture" in caplog.text


def test_a_refused_capture_says_why_in_its_error(env):
    _exited_with_target_applied(env)
    env.registry.current = OTHER
    assert recover(env)["state"] == "not_owned"
    runtime = _runtime(env, _next_process_manager(env))

    with pytest.raises(
        RuntimeError,
        match=r"did not retain the Tesseract target "
        r"\(enable=not_owned/proxy_taken_over\)",
    ):
        runtime._apply_system_proxy_capture_after_core_start(runner=None)

    assert env.registry.current == OTHER
    assert pending(env)
