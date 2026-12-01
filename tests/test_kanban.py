"""Tests for the default-off Kanban queue: atomic claims, no double work, restart recovery."""
import tempfile
import threading
import unittest
from pathlib import Path

import kanban


class TestKanban(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_claim_is_exclusive_across_concurrent_claimers(self):
        for index in range(4):
            kanban.enqueue(f"T0{index}", f"topic {index}", self.dir)
        claimed: list[tuple[str, str]] = []
        lock = threading.Lock()

        def worker(name: str) -> None:
            while True:
                task = kanban.claim_next(name, self.dir)
                if task is None:
                    return
                with lock:
                    claimed.append((task.id, name))

        threads = [threading.Thread(target=worker, args=(f"worker{i}",)) for i in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        ids = [task_id for task_id, _owner in claimed]
        self.assertEqual(len(ids), 4, "every task claimed exactly once")
        self.assertEqual(len(set(ids)), 4, "no task claimed twice")

    def test_two_claimers_split_work_without_overlap(self):
        for index in range(2):
            kanban.enqueue(f"T0{index}", f"topic {index}", self.dir)
        first = kanban.claim_next("A", self.dir)
        second = kanban.claim_next("B", self.dir)
        third = kanban.claim_next("C", self.dir)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertNotEqual(first.id, second.id)
        self.assertIsNone(third)

    def test_complete_requires_claim_owner(self):
        kanban.enqueue("T01", "topic", self.dir)
        task = kanban.claim_next("A", self.dir)
        self.assertFalse(kanban.complete(task.id, "B", self.dir))
        self.assertTrue(kanban.complete(task.id, "A", self.dir))
        self.assertEqual(kanban.list_tasks(self.dir)[0].status, "done")

    def test_stale_lock_from_crashed_claimer_is_reclaimed(self):
        kanban.enqueue("T01", "topic", self.dir)
        crashed = kanban.claim_next("crasher", self.dir)
        self.assertEqual(crashed.status, "claimed")
        # Simulate a restart: with a zero TTL the crashed claim is recoverable.
        reclaimed = kanban.claim_next("restart", self.dir, stale_seconds=0.0)
        self.assertIsNotNone(reclaimed)
        self.assertEqual(reclaimed.id, "T01")
        self.assertEqual(reclaimed.claimer, "restart")
        self.assertEqual(kanban.list_tasks(self.dir)[0].status, "claimed")

    def test_release_returns_task_to_pool(self):
        kanban.enqueue("T01", "topic", self.dir)
        task = kanban.claim_next("A", self.dir)
        self.assertTrue(kanban.release_task(task.id, "A", self.dir))
        again = kanban.claim_next("B", self.dir)
        self.assertEqual(again.id, "T01")
        self.assertEqual(again.claimer, "B")


if __name__ == "__main__":
    unittest.main()
