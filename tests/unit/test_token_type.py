import unittest

from backend.app.api.v1.router import _token_out
from backend.app.schemas import TokenOut


class _U:
    id = "1"
    username = "u"
    role = "Administrator"
    is_active = True


class TokenTypeTest(unittest.TestCase):
    def test_token_type_cookie(self):
        out = _token_out(_U())
        self.assertEqual(out["token_type"], "cookie")
        self.assertEqual(out["access_token"], "")
        self.assertEqual(TokenOut.model_validate(out).token_type, "cookie")
