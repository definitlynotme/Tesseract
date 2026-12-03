"""A failed first admission runs again on the same Core.

Up to 0.1.10 (seen with the Windows system proxy and a Gateway exit), one TLS
handshake timeout among the first admission's two FINAL-EXIT probes ended the
admission, and nothing ran it again on that Core.  The service read
"starting" (DATA_PLANE_FAILED) until it was stopped.  A cause
that passes by waiting (a probe or TLS timeout, the route moving under the
verifier) now gets a bounded, backed-off series of re-admissions on the same
Core, started by the monitor tick and logged.  A stop, a newer lifecycle or
another Core ends the series, and a refusal that waiting cannot change (the
Windows proxy kept by another client) is never retried.

Driven through the real ``start_core()``, admission worker, FINAL-EXIT
verifier, ``SystemProxyManager`` with its journal over an in-memory registry,
and ``_monitor_loop`` with its other duties stubbed, on the lifecycle harness
of ``test_desktop_runtime_recovery`` (fake runner and controller authority; no
Core process, no network).
"""

from __future__ import annotations

import dataclasses
import json
import logging
import sys
import threading
import time
from pathlib import Path

import pytest

import desktop_runtime
from desktop_runtime import (
    RuntimeStartCancelled,
    _initial_admission_failure_passes_by_waiting,
)
from runtime_egress_recovery import RuntimeEgressReadinessState
from system_proxy import ProxySettings
from tests import test_desktop_runtime_recovery as recovery

READY = RuntimeEgressReadinessState.READY
FAILED = RuntimeEgressReadinessState.DATA_PLANE_FAILED
PRE_START = ProxySettings(enabled=False, server="", override="")
OTHER_CLIENT = ProxySettings(enabled=True, server="127.0.0.1:7897", override="")
TLS_TIMEOUT = "_ssl.c:983: The handshake operation timed out"
STAGE_PREFIX = "Initial FINAL-EXIT admission stage="
RETRY_TICK = (
    "_queue_tier3_egress_activation",
    "_maybe_start_initial_egress_admission_retry",
)


class _LogLines(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())

    def stages(self) -> list[str]:
        return [
            line[len(STAGE_PREFIX):].split(" ", 1)[0]
            for line in self.lines
            if line.startswith(STAGE_PREFIX)
        ]

    def reasons(self, stage: str) -> list[str]:
        marker = f"{STAGE_PREFIX}{stage} "
        return [
            line.split(" reason=", 1)[1].split(" runtime_generation=", 1)[0]
            for line in self.lines
            if line.startswith(marker)
        ]


class _FinalExitProbes:
    """The admission's 204 probes through the mixed port.

    The first ``failures`` calls time out in the TLS handshake, the cause
    this series exists for; later calls succeed.
    """

    def __init__(self, failures: int = 0) -> None:
        self._lock = threading.Lock()
        self.failures = failures
        self.calls = 0
        self.during_probe = None

    def __call__(self, **_kwargs):
        with self._lock:
            self.calls += 1
            fail = self.failures > 0
            if fail:
                self.failures -= 1
        if self.during_probe is not None:
            self.during_probe()
        if fail:
            raise TimeoutError(TLS_TIMEOUT)
        return {"url": "https://cp.cloudflare.com", "status": 204, "latency_ms": 1}


class _CountingRunner(recovery.FakeLifecycleCoreRunner):
    def __init__(self) -> None:
        super().__init__()
        self.starts = 0

    def start(self):
        self.starts += 1
        return super().start()


_MONITOR_DUTIES = (
    "_write_runtime_lifecycle_heartbeat_if_due",
    "_sync_effective_egress_state_from_core",
    "_maybe_probe_runtime_failure_guard",
    "_wake_parked_tier3_pool_sync_if_causal_key_changed",
    "_queue_tier3_pool_sync_after_commit",
    "_retry_parked_tier3_online_growth",
    "_retry_kicked_tier3_pick",
    "_maybe_revalidate_tier3_runtime_qualification",
    "_persist_gateway_selection_binding",
    "_monitor_core_health",
    "_clear_last_error_if_runtime_healthy",
)


@pytest.fixture
def make_runtime(tmp_path: Path, monkeypatch):
    built = []

    def build(*, probes: _FinalExitProbes, delays, backend=None):
        monkeypatch.setattr(
            desktop_runtime,
            "_INITIAL_EGRESS_ADMISSION_RETRY_DELAYS_SECONDS",
            tuple(delays),
        )
        fixtures = recovery.DesktopRuntimeRecoveryTests()
        runtime = fixtures._runtime(
            tmp_path,
            backend or recovery.MemoryProxyBackend(PRE_START),
        )
        fixtures._install_injected_runtime_authority(runtime)
        log = _LogLines()
        logger = logging.getLogger(
            f"initial-admission-retry-{time.monotonic_ns()}"
        )
        logger.handlers.clear()
        logger.addHandler(log)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        runtime.logger = logger
        runtime.running = True
        runtime._desired_running = True
        runtime.network_mode = "system_proxy"
        manager = recovery.FakeTier3Manager()
        manager.run_cycle = lambda: None
        runtime.manager = manager
        runtime.write_mihomo_runtime_config = lambda: tmp_path / "mihomo-runtime.yaml"
        runner = _CountingRunner()
        runtime.core_runner = runner
        runtime.traffic_monitor = recovery.FakeTrafficMonitor()
        runtime._probe_mihomo_mixed_port_once = probes
        runtime._probe_runtime_leaf = lambda *_args, **_kwargs: {"delay": 25}
        # The WinINet host-path request needs a real Windows proxy stack.
        runtime._verify_system_proxy_host_capture = (
            lambda **_kwargs: {"required": True, "verified": True}
        )
        runtime._verify_final_exit_identity = lambda **_kwargs: {"state": "complete"}
        built.append(runtime)
        return runtime, runner, log

    yield build
    for runtime in built:
        runtime.stop_event.set()


def _start_and_settle(runtime) -> None:
    runtime.start_core()
    assert runtime._wait_for_tier3_egress_activation(timeout=30.0)


def _record_admission_requests(runtime) -> list[tuple[str, str]]:
    """Each admission requested from now on: (caller, caller's caller)."""

    requests: list[tuple[str, str]] = []
    queue = runtime._queue_egress_revalidation

    def recording_queue(mode):
        caller = sys._getframe(1)
        outer = caller.f_back
        requests.append(
            (caller.f_code.co_name, outer.f_code.co_name if outer else "")
        )
        return queue(mode)

    runtime._queue_egress_revalidation = recording_queue
    return requests


def _start_monitor(runtime) -> threading.Thread:
    """The real monitor loop; every duty but the admission retry is a no-op."""

    for name in _MONITOR_DUTIES:
        setattr(runtime, name, lambda *_args, **_kwargs: None)
    runtime._tier3_online_provider_cohort_frozen = lambda: False
    runtime._remote_refresh_egress_proxy_config = lambda: None
    thread = threading.Thread(
        target=runtime._monitor_loop,
        name="initial-admission-retry-monitor",
        daemon=True,
    )
    thread.start()
    return thread


def _wait_until(predicate, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return bool(predicate())


def _leave_proxy_record(runtime) -> None:
    """The journal entry a run that did not exit cleanly leaves behind."""

    runtime.runtime_state.path.write_text(
        json.dumps(
            {
                "system_proxy": {
                    "target": runtime.system_proxy.proxy_server(),
                    "original": {"enabled": False, "server": "", "override": ""},
                    "active": True,
                    "owner": "tesseract:earlier-run",
                    "phase": "applied",
                }
            }
        ),
        encoding="utf-8",
    )


def test_a_tls_timeout_terminal_runs_again_on_the_same_core_and_reaches_ready(
    make_runtime,
):
    probes = _FinalExitProbes(failures=1)
    runtime, runner, log = make_runtime(probes=probes, delays=(0.2, 15.0))

    _start_and_settle(runtime)

    # The 0.1.10 terminal: one of the two 204 probes timed out in TLS.
    assert runtime._runtime_egress_readiness.state is FAILED
    assert runtime._current_core_runtime_phase() == "formal_no_capture"
    assert log.reasons("terminal") == [TLS_TIMEOUT]
    assert log.stages()[-2:] == ["terminal", "retry_scheduled"]
    assert log.reasons("retry_scheduled") == [
        "re-admission 1/2 on the same Core in 0.2s"
    ]
    assert runtime.system_proxy.backend.read() == PRE_START
    core_generation = runtime._core_generation
    requests = _record_admission_requests(runtime)

    # From here nothing changes: no provider, network, Core or user event.
    monitor = _start_monitor(runtime)
    try:
        assert _wait_until(
            lambda: runtime._runtime_egress_readiness.state is READY
        ), log.stages()
        assert runtime._wait_for_tier3_egress_activation(timeout=30.0)
    finally:
        runtime.stop_event.set()
        monitor.join(timeout=5.0)

    assert runtime._current_core_runtime_phase() == "formal_capture"
    assert runtime.system_proxy.is_target_active()
    # The monitor tick's re-admission was the only admission after the
    # terminal, and it ran on the same Core: no restart, stop or reload.
    assert requests == [RETRY_TICK]
    assert probes.calls == 4
    assert runtime._core_generation == core_generation
    assert (runner.starts, runner.stopped, runner.hot_reloaded) == (1, False, 0)
    stages = log.stages()
    terminal = stages.index("terminal")
    assert stages[terminal:terminal + 3] == [
        "terminal", "retry_scheduled", "retry_started",
    ]
    assert "ready" in stages[terminal + 3:]
    assert log.reasons("retry_started") == ["re-admission 1/2 on the same Core"]
    # READY ends the series.
    assert runtime._initial_egress_admission_retry is None
    assert runtime._initial_egress_admission_retries_started == 0


def test_a_deadline_terminal_waits_for_the_stalled_admission_then_runs_again(
    make_runtime, monkeypatch,
):
    # Long enough for the two 204 probes to start under the capture reserve.
    monkeypatch.setattr(
        desktop_runtime, "_INITIAL_EGRESS_ADMISSION_DEADLINE_SECONDS", 5.5,
    )
    probes = _FinalExitProbes()
    runtime, runner, log = make_runtime(probes=probes, delays=(0.0, 0.0))
    release = threading.Event()
    host_proofs: list[int] = []

    def host_proof(**_kwargs):
        host_proofs.append(1)
        if len(host_proofs) == 1:
            # A callback that outlives the admission's lease.
            release.wait(30.0)
        return {"required": True, "verified": True}

    runtime._verify_system_proxy_host_capture = host_proof
    runtime.start_core()
    stalled = runtime._tier3_egress_activation_thread
    try:
        assert _wait_until(lambda: "deadline_terminal" in log.stages())
        stages = log.stages()
        assert stages[stages.index("deadline_terminal") + 1] == "retry_scheduled"
        assert runtime._runtime_egress_readiness.state is FAILED
        requests = _record_admission_requests(runtime)

        # Due, but the stalled admission still runs: nothing starts beside it.
        for _tick in range(3):
            runtime._maybe_retry_tier3_standby_activation()
        assert stalled.is_alive()
        assert requests == []
    finally:
        release.set()
    stalled.join(timeout=10.0)
    assert not stalled.is_alive()

    assert _wait_until(
        lambda: (
            runtime._maybe_retry_tier3_standby_activation()
            or runtime._runtime_egress_readiness.state is READY
        )
    ), log.stages()
    assert runtime._wait_for_tier3_egress_activation(timeout=30.0)
    assert runtime._current_core_runtime_phase() == "formal_capture"
    assert runtime.system_proxy.is_target_active()
    assert requests == [RETRY_TICK]
    assert (runner.starts, runner.stopped, runner.hot_reloaded) == (1, False, 0)
    assert log.reasons("retry_started") == ["re-admission 1/2 on the same Core"]


def test_a_windows_proxy_kept_by_another_client_is_never_retried(make_runtime):
    probes = _FinalExitProbes()
    runtime, runner, log = make_runtime(
        probes=probes,
        delays=(0.0, 0.0),
        backend=recovery.MemoryProxyBackend(OTHER_CLIENT),
    )
    _leave_proxy_record(runtime)

    _start_and_settle(runtime)

    assert runtime._runtime_egress_readiness.state is FAILED
    # The refusal carries the enable answer since the leftover-record fix.
    assert log.reasons("terminal") == [
        "Windows system proxy did not retain the Tesseract target "
        "(enable=not_owned/proxy_taken_over)"
    ]
    assert log.stages()[-2:] == ["terminal", "retry_not_scheduled"]
    assert log.reasons("retry_not_scheduled") == [
        "the cause does not pass by waiting"
    ]
    requests = _record_admission_requests(runtime)

    for _tick in range(3):
        runtime._maybe_retry_tier3_standby_activation()
        time.sleep(0.02)

    assert requests == []
    assert probes.calls == 2
    assert runtime._runtime_egress_readiness.state is FAILED
    assert runtime.system_proxy.backend.read() == OTHER_CLIENT
    assert runner.starts == 1


@pytest.mark.parametrize(
    "change, cancelled_because",
    [
        ("stop", None),
        ("next_run", "runtime lifecycle changed"),
        ("new_core", "Mihomo Core generation changed"),
        ("new_process", "Mihomo process changed"),
    ],
)
def test_a_stop_or_a_newer_run_or_core_ends_the_series(
    make_runtime, change, cancelled_because,
):
    probes = _FinalExitProbes(failures=1)
    runtime, runner, log = make_runtime(probes=probes, delays=(0.0, 0.0))
    _start_and_settle(runtime)
    assert log.stages()[-1] == "retry_scheduled"
    requests = _record_admission_requests(runtime)

    if change == "stop":
        runtime.request_stop()
    elif change == "next_run":
        runtime._lifecycle_revision += 1
    elif change == "new_core":
        with runtime._core_lifecycle_lock:
            runtime._core_generation += 1
    else:
        runner.status_payload["pid"] = 5150
    for _tick in range(3):
        runtime._maybe_retry_tier3_standby_activation()

    assert requests == []
    assert probes.calls == 2
    assert runtime._initial_egress_admission_retry is None
    if cancelled_because is None:
        # The stop itself ends the series; nothing is left to cancel.
        assert "retry_cancelled" not in log.stages()
    else:
        assert log.stages()[-1] == "retry_cancelled"
        assert log.reasons("retry_cancelled") == [cancelled_because]


def test_the_series_backs_off_and_ends_after_its_last_re_admission(make_runtime):
    probes = _FinalExitProbes(failures=10**6)
    runtime, runner, log = make_runtime(probes=probes, delays=(0.0, 0.05, 0.1))
    _start_and_settle(runtime)
    requests = _record_admission_requests(runtime)

    deadline = time.monotonic() + 20.0
    while "retry_exhausted" not in log.stages() and time.monotonic() < deadline:
        runtime._maybe_retry_tier3_standby_activation()
        assert runtime._wait_for_tier3_egress_activation(timeout=30.0)
        time.sleep(0.02)
    for _tick in range(3):
        runtime._maybe_retry_tier3_standby_activation()

    assert log.reasons("retry_scheduled") == [
        "re-admission 1/3 on the same Core in 0s",
        "re-admission 2/3 on the same Core in 0.05s",
        "re-admission 3/3 on the same Core in 0.1s",
    ]
    assert log.reasons("retry_exhausted") == [
        "3 re-admissions on this Core ended without a verified route"
    ]
    assert log.stages()[-1] == "retry_exhausted"
    assert requests == [RETRY_TICK] * 3
    assert probes.calls == 8
    assert runtime._runtime_egress_readiness.state is FAILED
    assert (runner.starts, runner.stopped) == (1, False)


def test_the_shipped_series_is_bounded_and_backs_off():
    delays = desktop_runtime._INITIAL_EGRESS_ADMISSION_RETRY_DELAYS_SECONDS
    assert 0 < len(delays) <= 10
    assert delays[0] >= 1.0
    assert list(delays) == sorted(delays)


@pytest.mark.parametrize(
    "cause",
    ["probe_timeout", "route_changed_before", "route_changed_during"],
)
def test_verifier_failures_that_pass_by_waiting_are_marked(make_runtime, cause):
    probes = _FinalExitProbes(failures=2 if cause == "probe_timeout" else 0)
    runtime, _runner, _log = make_runtime(probes=probes, delays=(0.0,))
    snapshot, _payload, _binding = runtime._refresh_loaded_runtime_authority()
    moved = dataclasses.replace(snapshot, route_epoch=snapshot.route_epoch + 1)
    if cause == "route_changed_before":
        runtime._runtime_egress_coordinator.set_current_snapshot(moved)
    elif cause == "route_changed_during":
        probes.during_probe = (
            lambda: runtime._runtime_egress_coordinator.set_current_snapshot(moved)
        )

    with pytest.raises(Exception) as caught:
        runtime._verify_runtime_final_exit(
            expected_snapshot=snapshot,
            timeout_seconds=2.0,
            require_controller_ready=False,
            required_successes=2,
            parallel_probes=True,
            total_timeout_cap_seconds=2.0,
            per_probe_timeout_cap_seconds=2.0,
        )

    expected = {
        "probe_timeout": TLS_TIMEOUT,
        "route_changed_before": "route changed before verification",
        "route_changed_during": "route changed during verification",
    }[cause]
    assert expected in str(caught.value)
    assert _initial_admission_failure_passes_by_waiting(caught.value)


def test_refusals_and_cancellations_do_not_pass_by_waiting(make_runtime):
    runtime, _runner, _log = make_runtime(probes=_FinalExitProbes(), delays=(0.0,))
    snapshot, _payload, _binding = runtime._refresh_loaded_runtime_authority()
    runtime._default_probe_urls = lambda: []
    with pytest.raises(Exception) as no_probe_url:
        runtime._verify_runtime_final_exit(
            expected_snapshot=snapshot, require_controller_ready=False,
        )

    assert "no neutral probe URL" in str(no_probe_url.value)
    assert not _initial_admission_failure_passes_by_waiting(no_probe_url.value)
    assert not _initial_admission_failure_passes_by_waiting(
        RuntimeError("Windows system proxy did not retain the Tesseract target")
    )
    assert not _initial_admission_failure_passes_by_waiting(
        RuntimeStartCancelled("runtime stop requested during system proxy capture")
    )
    # The admission's own deadline is a timeout and does pass by waiting.
    assert _initial_admission_failure_passes_by_waiting(
        TimeoutError("initial egress admission expired during system proxy activation")
    )
