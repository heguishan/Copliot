import unittest
from datetime import datetime, timedelta

from utils.session_store import InMemorySessionStore


class InMemorySessionStoreTest(unittest.TestCase):
    def test_create_and_get_returns_active_session_user_data(self):
        now = datetime(2026, 6, 10, 12, 0, 0)
        store = InMemorySessionStore(now=lambda: now)

        store.create(
            token="token-1",
            user_data={"user_id": 1, "username": "alice"},
            expires_at=now + timedelta(hours=1),
            jti="jti-1",
        )

        self.assertEqual(
            store.get("token-1"),
            {"user_id": 1, "username": "alice"},
        )
        self.assertFalse(store.is_revoked("token-1"))
        self.assertFalse(store.is_revoked("jti-1"))

    def test_revoke_removes_session_and_blacklists_token_and_jti(self):
        now = datetime(2026, 6, 10, 12, 0, 0)
        store = InMemorySessionStore(now=lambda: now)
        store.create(
            token="token-1",
            user_data={"user_id": 1},
            expires_at=now + timedelta(hours=1),
            jti="jti-1",
        )

        store.revoke("token-1")

        self.assertIsNone(store.get("token-1"))
        self.assertTrue(store.is_revoked("token-1"))
        self.assertTrue(store.is_revoked("jti-1"))

    def test_expired_sessions_are_not_returned_and_can_be_cleaned_up(self):
        current = [datetime(2026, 6, 10, 12, 0, 0)]
        store = InMemorySessionStore(now=lambda: current[0])
        store.create(
            token="token-1",
            user_data={"user_id": 1},
            expires_at=current[0] + timedelta(seconds=1),
            jti="jti-1",
        )

        current[0] = current[0] + timedelta(seconds=2)

        self.assertIsNone(store.get("token-1"))
        self.assertEqual(store.cleanup_expired(), 1)
        self.assertIsNone(store.get("token-1"))


if __name__ == "__main__":
    unittest.main()
