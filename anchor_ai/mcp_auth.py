"""OAuth for Anchor's remote MCP server, which acts as the resource server.

The server never logs anyone in. It accepts a bearer access token only when
the trusted issuer signed it, it names this server as its audience, it has not
expired, and it carries the scope the endpoint needs.
"""
import time
import uuid

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from mcp.server.auth.provider import AccessToken

REQUIRED_SCOPE = 'orders:read'


class JwtVerifier:
    """Implements the SDK's TokenVerifier protocol: one async method."""

    def __init__(self, *, issuer, audience, public_key_pem):
        self.issuer = issuer
        self.audience = audience
        self.key = serialization.load_pem_public_key(public_key_pem.encode())

    async def verify_token(self, token):
        try:
            claims = jwt.decode(
                token, self.key, algorithms=['ES256'],  # never 'none', never HS*
                issuer=self.issuer, audience=self.audience,
                options={'require': ['exp', 'iss', 'aud', 'sub']},
            )
        except jwt.PyJWTError:
            return None  # the SDK then answers 401 with a WWW-Authenticate header
        return AccessToken(
            token=token,
            client_id=str(claims.get('client_id', 'unknown')),
            scopes=str(claims.get('scope', '')).split(),
            expires_at=int(claims['exp']),
            resource=self.audience,
            subject=str(claims['sub']),
            claims={'iss': claims['iss'], 'tenant_id': claims.get('tenant_id')},
        )


class LocalIssuer:
    """Lab stand-in for a real authorization server: it only signs tokens.

    In production your identity provider issues tokens after a browser login
    with PKCE. Nothing here is a login flow.
    """

    def __init__(self, issuer='https://login.anchor.example'):
        self.issuer = issuer
        self._key = ec.generate_private_key(ec.SECP256R1())

    @property
    def public_key_pem(self):
        return self._key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo).decode()

    def mint(self, *, audience, tenant_id, scopes=(REQUIRED_SCOPE,), lifetime=300,
             issuer=None):
        now = int(time.time())
        claims = {'iss': issuer or self.issuer, 'aud': audience,
                  'sub': f'agent-{tenant_id}', 'client_id': 'anchor-console',
                  'tenant_id': tenant_id, 'scope': ' '.join(scopes),
                  'iat': now, 'exp': now + lifetime, 'jti': uuid.uuid4().hex}
        return jwt.encode(claims, self._key, algorithm='ES256')
