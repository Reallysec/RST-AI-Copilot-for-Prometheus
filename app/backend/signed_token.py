# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Signature check for what the gateway downloads: release manifests and content
packs.

Wire format: ``base64(json) "." base64(RSA-PSS / SHA-256 over the first part)``.
License tokens use the same format, but ``ee/`` verifies those with its own code
and its own copy of the key.
"""
from __future__ import annotations

import base64
import json
import logging
from typing import Any, Iterable

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

logger = logging.getLogger("rst.signed_token")

# In the official image this module is compiled, so neither an env var nor an edited
# PEM file can add a signer.
# Signs every release after 0.2.8; the product key below signs releases up to 0.2.8
# and content packs. Content packs stay on the product key while gateways on 0.2.7
# or older are in use: they all read the one shared pack and know only that key.
RELEASE_PUBLIC_KEY = b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEArln+yEjxrGyBqW1I9ey3
R811tSA/y7dKxAIH95dV8Zu9BObpHyks09TNPEjyoxmQTwbb9BpQ/A651J/KMSem
EZoiwZe/29hoHl9FYq+Y+zBl96Fm0yJfOeiql2PIXh47CRbd1Q2U3lFWSHOvpbXO
qaQEwgxF8yHxR2/FWaIG2/mBPbeEr65gGlPVRFyMqCM3nlOknr/RqcyXQEZe6/MV
vfO8//5s3N9tvhSsOuO2ECtGZ48fJjKOmSJzCGUZj1RJCmgRwEnYUI2aF6N/6NMh
+jY1ZR//HNPgGp7GjMuaLfMU+gST5sAExulXfOOYNFNHFV9t9ez9LmJZSHM74vFe
3K8kOKbTFrIY9Ko+gzADGJKxVQlOxgRYJsm4MejGl3jAO8qlX9bxjnuHikOBdzZS
MFIa3gfqgNkKWRjrRRvfqeC8/rFjCs+jMZpu4c1AontvkTCpzh2+NnxM80D4v2I0
Rl3kJhkrqa2EY98ntLrQMXL/sVphKVTI7rqUK5zlUcr1AgMBAAE=
-----END PUBLIC KEY-----
"""
# Same as keys/license_public.pem.
PRODUCT_PUBLIC_KEY = b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAiU03kOJ0131hcGVTInWP
qPL0fBGi0jnVnAlbxRAkQ6djLTaXqGrFA8+5S4VgYjP9/yC/3cyiaDcgTPE1kPCk
G3f9uXCwkLAkB+9udK4N5XGRPOrI3407G420iiYconuAxB9s2vOwrc/TFcCNBKzF
xnYK6CYszr7fIPWeYqyIa6UMjHhVI+1V+AGR3XynuyPLeRu+TYs0757IVG5J1MWN
wcXbhb1ivDMun3PZbH2H6lGQamsuEAe1CQUzlSyWCM6BFSUMMrMWMiy8FdyQpJ5R
Hovamqo8OxHDTadB2BhWEttu2mojlzS9eQO0c1zEMb+nxK7ilzoTTVJ8pAJd+JZI
k3Dk6CF0f1qAlby0CjlWZpSkvrnL51rq+LxkwknLapRjkcY/k5k2je7oU8d8Yk1J
JKXPMsm1kYz3inmhx+PuKdmUsHu0Cg4GyALwMPesB7jBQecxgR39/ve5b8Vtksql
38KuC/bQMWYtU4CJTze6g9flfbCJB0wT6MZdR/KmNeKHAgMBAAE=
-----END PUBLIC KEY-----
"""
# Plain-Python builds (tests, dev images, the open source build) may use another
# key; the compiled module never reads one.
KEY_OVERRIDE_ALLOWED = __file__.endswith(".py")


class SignedTokenError(Exception):
    """The token is malformed, or no trusted key signed it."""


def verify_token(token: str, public_pems: Iterable[bytes]) -> Any:
    """The decoded payload, once any one of the keys verifies the signature."""
    payload_b64, dot, sig_b64 = (token or "").strip().partition(".")
    if not dot or "." in sig_b64:
        raise SignedTokenError("token must be 'base64.base64'")
    try:
        message = payload_b64.encode("ascii")
        sig = base64.b64decode(sig_b64)
    except ValueError as e:
        raise SignedTokenError(f"token is not base64: {e}") from e
    for pem in public_pems:
        # One bad key in a rotation list must not block the others.
        try:
            key = serialization.load_pem_public_key(pem)
        except (ValueError, UnsupportedAlgorithm):
            key = None
        if not isinstance(key, rsa.RSAPublicKey):
            logger.warning("skipping unusable public key")
            continue
        try:
            # AUTO: signers differ in salt length (local files use the maximum,
            # KMS backends the hash length).
            key.verify(sig, message,
                       padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.AUTO),
                       hashes.SHA256())
        except InvalidSignature:
            continue
        try:
            return json.loads(base64.b64decode(payload_b64))
        except ValueError as e:
            raise SignedTokenError(f"payload is not valid JSON: {e}") from e
    raise SignedTokenError("RSA-PSS signature verification failed")
