import contextlib
import os
import sys
import types
import unittest

os.environ["AUTH_SECRET_KEY"] = "test-only-signing-key-that-is-at-least-32-chars"

db_stub = types.ModuleType("app.db")
db_stub.q = lambda *args, **kwargs: []


@contextlib.contextmanager
def unused_transaction():
    yield None


db_stub.transaction = unused_transaction
sys.modules["app.db"] = db_stub

from app.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    require_roles,
    verify_password,
)
from fastapi import HTTPException


class AuthTests(unittest.TestCase):
    def test_password_hash_verifies_only_matching_password(self):
        encoded = hash_password("a-long-unique-test-password")
        self.assertTrue(verify_password("a-long-unique-test-password", encoded))
        self.assertFalse(verify_password("a-different-test-password", encoded))

    def test_password_minimum_length_is_enforced(self):
        with self.assertRaises(HTTPException) as raised:
            hash_password("short")
        self.assertEqual(raised.exception.status_code, 422)

    def test_signed_access_token_round_trips_and_rejects_tampering(self):
        token = create_access_token(
            {"user_id": 7, "email": "user@example.test", "role": "user"}
        )
        self.assertEqual(decode_access_token(token)["sub"], 7)
        parts = token.split(".")
        parts[2] = ("A" if parts[2][0] != "A" else "B") + parts[2][1:]
        with self.assertRaises(HTTPException) as raised:
            decode_access_token(".".join(parts))
        self.assertEqual(raised.exception.status_code, 401)

    def test_user_role_cannot_pass_crew_authorization(self):
        with self.assertRaises(HTTPException) as raised:
            require_roles({"role": "user"}, "administrator", "crue")
        self.assertEqual(raised.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
