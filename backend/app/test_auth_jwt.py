"""Real RSA/JWK verification and algorithm-confusion regression coverage."""
import base64
import hashlib
import hmac
import json
import time
import unittest
from unittest.mock import patch

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app import auth


class IdentityJWTTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(cls.private_key.public_key()))
        cls.jwk.update(kid="fixture-key", alg="RS256", use="sig")

    def setUp(self):
        self.claims = {"sub": "fixture-user", "iss": auth.OIDC_ISSUER_URL, "aud": 'engos-api',
            "exp": int(time.time()) + 300, "name": "Fixture", "realm_access": {"roles": ["Developer"]}}
        self.keys = patch.object(auth, "_jwks", return_value={"keys": [dict(self.jwk)]})
        self.lookup = self.keys.start()
        self.addCleanup(self.keys.stop)

    def token(self, claims=None, key=None, headers=None):
        return jwt.encode(self.claims if claims is None else claims, key or self.private_key,
            algorithm="RS256", headers={"kid": "fixture-key", **(headers or {})})

    def principal(self, token):
        return auth.current_principal(authorization="Bearer " + token, x_dev_user=None, x_dev_role=None)

    def reject(self, token):
        with self.assertRaises(HTTPException) as caught:
            self.principal(token)
        self.assertEqual(401, caught.exception.status_code)
        self.assertEqual("Invalid identity token", caught.exception.detail)

    def test_valid_rsa_token_preserves_identity_and_role_boundaries(self):
        principal = self.principal(self.token())
        self.assertEqual("fixture-user", principal.subject)
        self.assertEqual("Developer", principal.role)
        self.assertFalse(principal.is_platform_admin)
        self.claims["realm_access"]["roles"].append("engos-platform-admin")
        self.assertTrue(self.principal(self.token()).is_platform_admin)
        self.claims["realm_access"]["roles"] = []
        self.claims["role"] = "engos-platform-admin"
        self.assertFalse(self.principal(self.token()).is_platform_admin)

    def test_only_a_boolean_verified_email_claim_is_trusted(self):
        for value in (True, False, None, 'true', 1):
            with self.subTest(value=value):
                principal = self.principal(self.token({**self.claims, 'email': 'invitee@example.test', 'email_verified': value}))
                self.assertEqual(value is True, principal.email_verified)

    def test_missing_or_foreign_audience_cannot_authenticate_even_with_dev_headers(self):
        for audience in (None, 'foreign-api', ['foreign-api']):
            claims = {**self.claims, 'aud': audience}
            self.reject(self.token(claims))

    def test_unrecognized_realm_roles_do_not_mask_the_assigned_application_role(self):
        self.claims['realm_access']['roles'] = ['default-roles-engos', 'offline_access', 'Developer']
        self.assertEqual('Developer', self.principal(self.token()).role)

    def test_malformed_or_unbounded_identity_fields_fail_with_a_generic_unauthorized_response(self):
        for claims in ({'email': ['not-an-email']}, {'email': 'x' * 321}, {'sub': 'x' * 256}):
            self.reject(self.token({**self.claims, **claims}))

    def test_der_public_key_hmac_forgery_and_unsigned_tokens_are_rejected_before_jwks(self):
        # Construct the advisory's HS256 forgery without depending on a JWT
        # library accepting the unsafe DER-as-HMAC key in its encoder.
        encode = lambda value: base64.urlsafe_b64encode(value).rstrip(b"=")
        header = encode(json.dumps({"alg": "HS256", "kid": "fixture-key"}).encode())
        payload = encode(json.dumps(self.claims).encode())
        message = header + b"." + payload
        der = self.private_key.public_key().public_bytes(serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo)
        forged = message + b"." + encode(hmac.new(der, message, hashlib.sha256).digest())
        self.reject(forged.decode())
        self.reject(jwt.encode(self.claims, None, algorithm="none", headers={"kid": "fixture-key"}))
        self.lookup.assert_not_called()

    def test_invalid_signature_issuer_expiry_and_missing_required_claims_are_rejected(self):
        other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.reject(self.token(key=other_key))
        for claims in ({**self.claims, "iss": "https://wrong.example"},
                       {**self.claims, "exp": int(time.time()) - 60},
                       {**self.claims, "nbf": int(time.time()) + 300}):
            with self.subTest(claims=claims):
                self.reject(self.token(claims))
        for missing in ("exp", "iss", "sub"):
            self.reject(self.token({k: v for k, v in self.claims.items() if k != missing}))
        self.reject("malformed")

    def test_key_rotation_refreshes_once_and_unknown_kid_fails_closed(self):
        self.lookup.side_effect = [{"keys": []}, {"keys": [self.jwk]}]
        self.assertEqual("fixture-user", self.principal(self.token()).subject)
        self.lookup.cache_clear.assert_called_once()
        self.lookup.side_effect = [{"keys": []}, {"keys": []}]
        self.reject(self.token())

    def test_encryption_symmetric_and_mismatched_algorithm_jwks_are_rejected(self):
        for key in ({**self.jwk, "use": "enc"}, {**self.jwk, "alg": "HS256"},
                    {"kid": "fixture-key", "kty": "oct", "k": "c2VjcmV0"},
                    {"kid": "fixture-key", "kty": "RSA", "n": "invalid"}):
            self.lookup.return_value = {"keys": [key]}
            self.reject(self.token())

    def test_provider_failure_does_not_fall_back_to_development_identity(self):
        self.lookup.side_effect = httpx.ConnectError("test-only issuer unavailable")
        with self.assertRaises(HTTPException) as caught:
            auth.current_principal(authorization="Bearer " + self.token(), x_dev_user="Fixture", x_dev_role="Admin")
        self.assertEqual(401, caught.exception.status_code)


if __name__ == "__main__":
    unittest.main()
