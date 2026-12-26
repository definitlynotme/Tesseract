"""An automatic refresh publishes the fetched nodes before it checks them.  Until
that round ends, the counts on display keep the nodes it replaced
(manager._hold_display_counts_locked); the nodes themselves are not touched."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Callable
from unittest.mock import patch

import pytest

import manager as manager_module
from alerts import AlertManager
from manager import ProxyTierManager
from models import Node, NodeStatus

URL = "https://subscription.example/list"
LAYERS = ("tier2", "exit")
ALIVE, SLOW, DEAD, UNKNOWN = NodeStatus.ALIVE, NodeStatus.SLOW, NodeStatus.DEAD, NodeStatus.UNKNOWN


def _fetched(name: str, **changes: Any) -> Node:
    """A node as the subscription parser returns it: never checked."""

    return Node(**{
        "name": name, "protocol": "ss", "address": f"{name}.example", "port": 8388,
        "method": "aes-256-gcm", "password": f"{name}-password", "source": URL, "sources": [URL],
        "extra": {"source": URL, "source_type": "subscription_url"}, **changes,
    })


def _checked(node: Node, status: NodeStatus = ALIVE) -> Node:
    checked = node.clone()
    checked.status = status
    checked.latency_ms = 120.0 if status in {ALIVE, SLOW} else None
    checked.suspicious_reason = "timed out" if status is DEAD else None
    checked.last_checked_at = "2026-12-26T08:00:00+00:00"
    return checked


def _manager(temp_path: Path, tier: str, *before: Node, urls: tuple[str, ...] = (URL,)) -> ProxyTierManager:
    """A Manager whose layer holds ``before``."""

    nodes_file = temp_path / "nodes.json"
    nodes_file.write_text('{"generated_at":"","metadata":{"tier":"tier3","source_count":0},"nodes":[]}', encoding="utf-8")
    sources_file = temp_path / "sources.yaml"
    sources_file.write_text("github_repos: []\nsubscription_urls: []\nlocal_files: []\n", encoding="utf-8")
    config: dict[str, Any] = {
        "paths": {
            "sources_file": str(sources_file),
            "tier3_nodes_file": str(nodes_file),
            "tier2_cache_file": str(temp_path / "tier2_cache.json"),
            "exit_cache_file": str(temp_path / "exit_cache.json"),
            "tier_observation_cache_file": str(temp_path / "tier_observation_cache.json"),
        },
        "tiers": {
            "tier1": {"nodes": []},
            "tier2": {},
            "tier3": {"enabled": False},
            "exit": {},
        },
        "testing": {"tcp_timeout": 1, "concurrency": 5, "slow_threshold_ms": 1000, "validation_mode": "tcp_only"},
    }
    config["tiers"][tier]["subscription_urls"] = list(urls)
    manager = ProxyTierManager(
        config=config,
        logger=logging.getLogger("test-refresh-display-counts"),
        alerts=AlertManager(
            {"desktop": {"enabled": False}, "telegram": {"enabled": False}, "sound": {"enabled": False}},
            logging.getLogger("test-refresh-display-counts-alerts"),
        ),
    )
    for node in before:
        node.tier = tier
    manager.runtime_nodes[tier] = list(before)
    return manager


def _counts(manager: ProxyTierManager, tier: str) -> tuple[int, int]:
    status = manager.compact_tiers_count_status()
    assert status["pool"] == status["tiers"][tier]  # the only layer with nodes here
    return status["tiers"][tier]["usable"], status["tiers"][tier]["total"]


def _automatic_round(
    manager: ProxyTierManager, tier: str, fetched: list[Node], check: Callable[[list[Node]], list[Node]],
) -> None:
    """The scheduled round: refresh, then ``check`` in place of the network tests."""

    async def test_nodes(nodes: list[Node], **_kwargs: Any) -> list[Node]:
        return check(nodes)

    run = manager.check_tier2 if tier == "tier2" else manager.check_exit
    with patch.object(manager, "_collect_remote_subscription_nodes", return_value=fetched), patch.object(
        manager_module, "test_nodes", test_nodes
    ):
        run(force_remote_refresh=True)


@pytest.mark.parametrize("tier", LAYERS)
@pytest.mark.parametrize("names", (("a", "b", "c", "d"), ("w", "x", "y", "z")), ids=("same nodes and one more", "all replaced"))
def test_the_counts_change_once_when_the_round_ends(tmp_path: Path, tier: str, names: tuple[str, ...]) -> None:
    manager = _manager(tmp_path, tier, _checked(_fetched("a")), _checked(_fetched("b"), SLOW), _checked(_fetched("c"), DEAD))
    assert _counts(manager, tier) == (2, 3)
    during: list[Any] = []

    def check(nodes: list[Node]) -> list[Node]:
        during.append((_counts(manager, tier), {node.status for node in manager.runtime_nodes[tier]}))
        return [_checked(node, DEAD if node.name == names[0] else ALIVE) for node in nodes]

    _automatic_round(manager, tier, [_fetched(name) for name in names], check)

    # Display only: the layer itself holds the fetched, unchecked nodes.
    assert during == [((2, 3), {UNKNOWN})]
    assert _counts(manager, tier) == (3, 4)


@pytest.mark.parametrize("tier", LAYERS)
def test_a_layer_that_really_went_down_reads_as_down_after_the_round(tmp_path: Path, tier: str) -> None:
    manager = _manager(tmp_path, tier, _checked(_fetched("a")), _checked(_fetched("b")))

    _automatic_round(manager, tier, [_fetched("a"), _fetched("b")], lambda nodes: [_checked(node, DEAD) for node in nodes])

    assert _counts(manager, tier) == (0, 2)


def test_a_failure_observed_during_the_round_shows_at_once(tmp_path: Path) -> None:
    failing = _checked(_fetched("a"))
    manager = _manager(tmp_path, "tier2", failing, _checked(_fetched("b")))
    during: list[tuple[int, int]] = []

    def check(nodes: list[Node]) -> list[Node]:
        manager.apply_runtime_health_observation({
            "tier": "tier2", "pool_kind": "tier2", "identity": manager._node_identity(failing), "proxy_name": "a",
            "source": "mihomo_stdout", "verdict": "confirmed", "failure_domain": "node",
            "incident_id": "incident-1", "failure_epoch": 1, "required_passes": 1, "quarantine_token": "token-1",
            "runtime_generation": manager.runtime_generation, "core_generation": 1, "semantic_digest": "digest-a",
            "observed_monotonic": time.monotonic(),
        })
        during.append(_counts(manager, "tier2"))
        return [_checked(node) for node in nodes]

    _automatic_round(manager, "tier2", [_fetched("a"), _fetched("b")], check)

    assert during == [(1, 2)]


@pytest.mark.parametrize("tier", LAYERS)
@pytest.mark.parametrize("ending", ("no result", "error", "stopped"))
def test_the_hold_never_outlives_its_round(tmp_path: Path, tier: str, ending: str) -> None:
    manager = _manager(tmp_path, tier, _checked(_fetched("a")), _checked(_fetched("b")))
    during: list[tuple[int, int]] = []

    def check(nodes: list[Node]) -> list[Node]:
        during.append(_counts(manager, tier))
        if ending == "error":
            raise RuntimeError("the checks broke")
        if ending == "stopped":
            manager._tier3_cancel_event.set()
        return []

    fetched = [_fetched("a"), _fetched("b"), _fetched("c")]
    if ending == "error":
        with pytest.raises(RuntimeError, match="the checks broke"):
            _automatic_round(manager, tier, fetched, check)
    else:
        _automatic_round(manager, tier, fetched, check)

    assert during == [(2, 2)]
    # Nothing was decided: the layer is shown as it now is, not as it was.
    assert _counts(manager, tier) == (0, 3)


@pytest.mark.parametrize("tier", LAYERS)
@pytest.mark.parametrize("before", ((), (DEAD, DEAD)), ids=("empty", "all down"))
def test_a_layer_without_a_usable_node_is_counted_as_fetched(tmp_path: Path, tier: str, before: tuple[NodeStatus, ...]) -> None:
    manager = _manager(tmp_path, tier, *(_checked(_fetched(name), status) for name, status in zip("ab", before)))
    during: list[tuple[int, int]] = []

    def check(nodes: list[Node]) -> list[Node]:
        during.append(_counts(manager, tier))
        return [_checked(node) for node in nodes]

    _automatic_round(manager, tier, [_fetched("a"), _fetched("b"), _fetched("c")], check)

    assert during == [(0, 3)]
    assert _counts(manager, tier) == (3, 3)


def test_a_configured_gateway_keeps_its_count_without_any_subscription(tmp_path: Path) -> None:
    # With a Gateway in use, every round reloads the configured ones unchecked.
    manager = _manager(tmp_path, "exit", _checked(_fetched("isp")), urls=())
    during: list[tuple[int, int]] = []

    def check(nodes: list[Node]) -> list[Node]:
        during.append(_counts(manager, "exit"))
        return [_checked(node, DEAD) for node in nodes]

    with patch.object(manager, "_exit_tier_configured", return_value=True), patch.object(
        manager, "_load_exit_static_nodes", side_effect=lambda: [_fetched("isp")]
    ):
        _automatic_round(manager, "exit", [], check)

    assert during == [(1, 1)]
    assert _counts(manager, "exit") == (0, 1)
