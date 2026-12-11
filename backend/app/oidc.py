"""Verify authorization-code sign-in against a configured OpenID Connect issuer."""

import base64
from dataclasses import dataclass, field
from hashlib import sha256
from urllib.parse import quote_plus, urlsplit

import httpx
import jwt

SIGNING_ALGORITHM = "RS256"


class SignInRejected(Exception):
    """The provider did not establish a valid identity."""


class ProviderUnavailable(Exception):
    """The configured provider could not complete the exchange."""


def is_https_url(value: str) -> bool:
    try:
        url = urlsplit(value)
        return bool(
            url.scheme == "https" and url.hostname and url.username is None and not url.fragment
        )
    except ValueError:
        return False


def base64url_sha256(value: str) -> str:
    return base64.urlsafe_b64encode(sha256(value.encode("ascii")).digest()).rstrip(b"=").decode()


@dataclass(frozen=True)
class OIDCSettings:
    issuer: str
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str

    def __post_init__(self) -> None:
        if not is_https_url(self.issuer) or "?" in self.issuer:
            raise ValueError("OIDC_ISSUER must be an HTTPS issuer URL")
        if not self.client_id or not self.client_secret:
            raise ValueError("OIDC client credentials are required")


class OpenIDConnect:
    def __init__(self, settings: OIDCSettings, *, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.transport = transport

    def _discovery(self, client: httpx.Client) -> dict:
        url = self.settings.issuer.rstrip("/") + "/.well-known/openid-configuration"
        metadata = self._json(client.get, url)
        if metadata.get("issuer") != self.settings.issuer:
            raise ProviderUnavailable()
        for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            endpoint = metadata.get(name)
            if not isinstance(endpoint, str) or not is_https_url(endpoint):
                raise ProviderUnavailable()
        return metadata

    @staticmethod
    def _json(request, url: str, **kwargs) -> dict:
        try:
            response = request(url, **kwargs)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
            raise ProviderUnavailable() from exc
        if not isinstance(data, dict):
            raise ProviderUnavailable()
        return data

    def authorization_url(self, state: str, nonce: str, verifier: str) -> str:
        with httpx.Client(transport=self.transport, timeout=5) as client:
            endpoint = self._discovery(client)["authorization_endpoint"]
        return str(
            httpx.URL(endpoint).copy_merge_params(
                {
                    "client_id": self.settings.client_id,
                    "redirect_uri": self.settings.redirect_uri,
                    "response_type": "code",
                    "scope": "openid",
                    "state": state,
                    "nonce": nonce,
                    "code_challenge": base64url_sha256(verifier),
                    "code_challenge_method": "S256",
                }
            )
        )

    def verified_subject(self, code: str, nonce: str, verifier: str) -> str:
        with httpx.Client(transport=self.transport, timeout=5) as client:
            metadata = self._discovery(client)
            try:
                response = client.post(
                    metadata["token_endpoint"],
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": self.settings.redirect_uri,
                        "code_verifier": verifier,
                    },
                    auth=(
                        quote_plus(self.settings.client_id),
                        quote_plus(self.settings.client_secret),
                    ),
                )
                if response.status_code == 400:
                    raise SignInRejected()
                response.raise_for_status()
                tokens = response.json()
            except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
                raise ProviderUnavailable() from exc
            if not isinstance(tokens, dict) or not isinstance(tokens.get("id_token"), str):
                raise SignInRejected()

            jwks = self._json(client.get, metadata["jwks_uri"])
        return self._verify_id_token(tokens, jwks, nonce)

    def _verify_id_token(self, tokens: dict, jwks: dict, nonce: str) -> str:
        id_token = tokens["id_token"]
        try:
            header = jwt.get_unverified_header(id_token)
            keys = jwks.get("keys")
            if header.get("alg") != SIGNING_ALGORITHM or not isinstance(keys, list):
                raise SignInRejected()
            matching = [
                key
                for key in keys
                if isinstance(key, dict)
                and key.get("kty") == "RSA"
                and key.get("use", "sig") == "sig"
                and key.get("alg", SIGNING_ALGORITHM) == SIGNING_ALGORITHM
                and ("kid" not in header or key.get("kid") == header["kid"])
                and "verify" in key.get("key_ops", ["verify"])
            ]
            if len(matching) != 1:
                raise SignInRejected()
            key = jwt.PyJWK.from_dict(matching[0], algorithm=SIGNING_ALGORITHM)
            if key.key.key_size < 2048:
                raise SignInRejected()
            claims = jwt.decode(
                id_token,
                key.key,
                algorithms=[SIGNING_ALGORITHM],
                audience=self.settings.client_id,
                issuer=self.settings.issuer,
                options={"require": ["iss", "aud", "sub", "exp", "iat", "nonce"]},
            )
        except (jwt.PyJWTError, ValueError, TypeError) as exc:
            raise SignInRejected() from exc

        audiences = claims["aud"]
        multiple_audiences = isinstance(audiences, list) and len(audiences) > 1
        if (multiple_audiences or "azp" in claims) and claims.get("azp") != self.settings.client_id:
            raise SignInRejected()
        subject = claims["sub"]
        if claims["nonce"] != nonce or not subject.isascii() or not 0 < len(subject) <= 255:
            raise SignInRejected()
        if "at_hash" in claims:
            access_token = tokens.get("access_token")
            if not isinstance(access_token, str) or not access_token.isascii():
                raise SignInRejected()
            digest = sha256(access_token.encode("ascii")).digest()[:16]
            expected = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            if claims["at_hash"] != expected:
                raise SignInRejected()
        return subject
