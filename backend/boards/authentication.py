import logging
import threading
import time

import jwt
import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import EntraIdentity

logger = logging.getLogger(__name__)

ISSUER_TEMPLATE = "https://login.microsoftonline.com/{tenantid}/v2.0"
KEYS_TTL = 60 * 60 # microsoft rotates signing keys; refetch at most hourly...
REFETCH_COOLDOWN = 5 * 60 # ...or when an unknown key id shows up, but not more often than this
RETRY_AFTER_FAILURE = 30 # if microsoft is unreachable, keep using the old keys and retry only this often


class MicrosoftKeys:
    # cache of microsoft's public signing keys: kid -> (key, issuer the key may sign for)
    def __init__(self):
        self._keys = {}
        self._fetched_at = None # never fetched yet (monotonic time starts at boot, so 0 isn't "long ago")
        self._failed_at = None # last failed fetch
        self._lock = threading.Lock()

    def _fetch(self):
        response = requests.get(settings.ENTRA_JWKS_URL, timeout=5)
        response.raise_for_status()
        return response.json()["keys"]

    def _refresh(self):
        keys = {}
        for data in self._fetch():
            if data.get("kty") == "RSA" and data.get("kid"):
                keys[data["kid"]] = (jwt.PyJWK(data, algorithm="RS256").key, data.get("issuer"))
        self._keys = keys
        self._fetched_at = time.monotonic()

    def get(self, kid):
        with self._lock:
            now = time.monotonic()
            age = None if self._fetched_at is None else now - self._fetched_at
            wanted = age is None or age > KEYS_TTL or (kid not in self._keys and age > REFETCH_COOLDOWN)
            allowed = self._failed_at is None or now - self._failed_at > RETRY_AFTER_FAILURE
            if wanted and allowed:
                try:
                    self._refresh()
                    self._failed_at = None
                except (requests.RequestException, KeyError, ValueError, jwt.PyJWKError):
                    # don't retry on every request: each try can block up to the timeout while holding the lock
                    self._failed_at = now
                    logger.warning("could not fetch microsoft signing keys", exc_info=True)
            if not self._keys:
                raise AuthenticationFailed("Can't reach Microsoft to check the sign-in. Try again in a moment.")
            return self._keys.get(kid)


microsoft_keys = MicrosoftKeys()


class EntraIDAuthentication(BaseAuthentication):
    # accepts access tokens issued by microsoft entra id for this api and maps them to a local user
    def authenticate_header(self, request):
        return 'Bearer realm="api"' # makes drf answer 401 (not 403) when the token is missing or bad

    def authenticate(self, request):
        parts = get_authorization_header(request).split()
        if len(parts) != 2 or parts[0].lower() != b"bearer":
            return None
        token = parts[1].decode("latin-1")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError:
            return None
        if header.get("alg") != "RS256":
            return None # not a microsoft token (password login tokens are hs256): let the next class try
        claims = self.validate(token, header)
        return self.user_for(claims), claims

    def reject(self, reason):
        # the client only learns that the token was refused; the reason goes to the server log
        logger.info("rejected microsoft token: %s", reason)
        raise AuthenticationFailed("Invalid Microsoft token.")

    def validate(self, token, header):
        if not settings.ENTRA_CLIENT_ID:
            raise AuthenticationFailed("Microsoft sign-in isn't configured on this server (ENTRA_CLIENT_ID is missing).")
        found = microsoft_keys.get(header.get("kid"))
        if found is None:
            self.reject("unknown signing key")
        key, key_issuer = found
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=[settings.ENTRA_CLIENT_ID, f"api://{settings.ENTRA_CLIENT_ID}"], # issued for this api only
                options={"require": ["exp", "iat", "nbf", "iss", "aud", "tid", "oid"]},
                leeway=60, # small clock differences between servers
            )
        except jwt.InvalidTokenError as error:
            self.reject(error)

        # multitenant: the issuer must be exactly the user's own tenant, and the key must be allowed to sign for it
        expected_issuer = ISSUER_TEMPLATE.format(tenantid=claims["tid"])
        if claims["iss"] != expected_issuer:
            self.reject("wrong issuer")
        if key_issuer and key_issuer.replace("{tenantid}", claims["tid"]) != expected_issuer:
            self.reject("key not valid for this issuer")
        if settings.ENTRA_SCOPE not in claims.get("scp", "").split():
            self.reject("missing the access_as_user scope")
        if claims.get("azp") != settings.ENTRA_CLIENT_ID:
            self.reject("token requested by another app") # only MiniJira's own frontend may call the api
        return claims

    def user_for(self, claims):
        # (tenant, object id) identifies a microsoft account for good; the username is only a display name
        identity = EntraIdentity.objects.select_related("user").filter(tenant_id=claims["tid"], object_id=claims["oid"]).first()
        if identity is not None:
            return identity.user
        try:
            with transaction.atomic():
                user = get_user_model()(username=self.free_username(claims))
                user.set_unusable_password() # microsoft accounts can't use the password login
                user.save()
                EntraIdentity.objects.create(user=user, tenant_id=claims["tid"], object_id=claims["oid"])
                return user
        except IntegrityError: # two first requests at the same time: the other one created it
            return EntraIdentity.objects.get(tenant_id=claims["tid"], object_id=claims["oid"]).user

    def free_username(self, claims):
        # usually the email; never reuses an existing username, so nobody can take over a local account
        User = get_user_model()
        base = (claims.get("preferred_username") or claims.get("email") or f"user-{claims['oid'][:8]}")[:140]
        username, n = base, 2
        while User.objects.filter(username__iexact=username).exists():
            username, n = f"{base}-{n}", n + 1
        return username


class PasswordJWTAuthentication(JWTAuthentication):
    # tokens from the local password login; ignored when PASSWORD_LOGIN_ENABLED is false
    def authenticate(self, request):
        if not settings.PASSWORD_LOGIN_ENABLED:
            return None
        return super().authenticate(request)
