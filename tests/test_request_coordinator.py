import unittest

from request_coordinator import RequestCoordinator


class RequestCoordinatorTests(unittest.TestCase):
    def test_submit_when_idle_should_accept(self):
        rc = RequestCoordinator()
        accepted = rc.submit_or_queue("q1", "o1")
        self.assertTrue(accepted)

    def test_submit_when_busy_should_queue_latest(self):
        rc = RequestCoordinator()
        self.assertTrue(rc.submit_or_queue("q1", "o1"))
        self.assertFalse(rc.submit_or_queue("q2", "o2"))
        pending = rc.finish_and_get_pending()
        self.assertEqual(pending, ("q2", "o2"))

    def test_clear_should_reset_all_states(self):
        rc = RequestCoordinator()
        self.assertTrue(rc.submit_or_queue("q1", "o1"))
        self.assertFalse(rc.submit_or_queue("q2", "o2"))
        rc.clear()
        self.assertTrue(rc.submit_or_queue("q3", "o3"))
        self.assertIsNone(rc.finish_and_get_pending())


if __name__ == "__main__":
    unittest.main()
