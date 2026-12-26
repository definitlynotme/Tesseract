from __future__ import annotations

import threading

from tier3_admission_commit_queue import Tier3AdmissionCommitQueue
from tier3_validation_protocol import (
    AdmissionCommitted,
    AdmissionIntent,
    AdmissionRejected,
)


def _intent(index: int) -> AdmissionIntent:
    return AdmissionIntent(
        refresh_epoch="epoch",
        candidate_digest=f"candidate-{index}",
        config_digest="config",
        lease_id=f"lease-{index}",
        sequence=index,
        worker_id=0,
        worker_generation=1,
        node_json="{}",
        report_json="{}",
    )


class _Recorder:
    """Logs what the queue does; the commit of intent 0 waits for ``release``."""

    def __init__(self, *, store_error: Exception | None = None, **options) -> None:
        self.log: list[tuple[str, object]] = []
        self.committing = threading.Event()
        self.release = threading.Event()
        self.store_error = store_error
        self.queue = Tier3AdmissionCommitQueue(
            self._commit, self._result, store_waiting=self._store, **options
        )
        self.queue.start()

    def _commit(self, intent: AdmissionIntent) -> AdmissionCommitted:
        self.log.append(("commit", intent.sequence))
        if intent.sequence == 0:
            self.committing.set()
            assert self.release.wait(5)
        return AdmissionCommitted(
            refresh_epoch=intent.refresh_epoch,
            candidate_digest=intent.candidate_digest,
            lease_id=intent.lease_id,
            sequence=intent.sequence,
            pool_revision=intent.sequence,
            net_new_pool_growth=True,
        )

    def _store(self, intents: list[AdmissionIntent]) -> None:
        self.log.append(("store", [intent.sequence for intent in intents]))
        if self.store_error is not None:
            raise self.store_error

    def _result(self, intent: AdmissionIntent, result) -> None:
        rejected = isinstance(result, AdmissionRejected)
        self.log.append(
            (result.reason if rejected else "committed", intent.sequence)
        )

    def run(self, *waiting: int) -> list[tuple[str, object]]:
        """Queue ``waiting`` while the first commit is busy, then finish."""

        assert self.queue.put_nowait(_intent(0))
        assert self.committing.wait(5)
        for index in waiting:
            assert self.queue.put_nowait(_intent(index))
        assert self.queue.pending_count() == 1 + len(waiting)
        self.release.set()
        assert self.queue.stop(timeout_seconds=5)
        assert self.queue.pending_count() == 0
        return self.log


def _committed(*indexes: int) -> list[tuple[str, object]]:
    return [(step, index) for index in indexes for step in ("commit", "committed")]


def test_waiting_intents_are_stored_together_and_committed_in_order() -> None:
    assert _Recorder().run(1, 2, 3) == [
        *_committed(0),
        ("store", [1, 2, 3]),
        *_committed(1, 2, 3),
    ]


def test_an_intent_on_its_own_is_committed_at_once() -> None:
    assert _Recorder().run() == _committed(0)
    assert _Recorder().run(1) == _committed(0, 1)


def test_a_group_is_bounded() -> None:
    assert _Recorder(group_limit=2).run(1, 2, 3, 4, 5) == [
        *_committed(0),
        ("store", [1, 2]),
        *_committed(1, 2),
        ("store", [3, 4]),
        *_committed(3, 4),
        *_committed(5),
    ]


def test_every_intent_is_committed_when_the_shared_store_fails() -> None:
    assert _Recorder(store_error=OSError("disk")).run(1, 2) == [
        *_committed(0),
        ("store", [1, 2]),
        *_committed(1, 2),
    ]


def test_a_repeated_intent_is_neither_stored_nor_committed_again() -> None:
    assert _Recorder().run(1, 0, 2, 1) == [
        *_committed(0),
        ("store", [1, 2]),
        *_committed(1),
        ("duplicate_admission_intent", 0),
        *_committed(2),
        ("duplicate_admission_intent", 1),
    ]
