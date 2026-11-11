"""Load decrypted SnoWind credentials from API-key auth bindings."""

from __future__ import annotations

import json
from typing import Protocol

from core.helper import encrypter
from services.data_source.entities.snowind_import import SnowindAuthType, SnowindCredentials
from services.data_source.snowind.client import SnowindClient


class SnowindBindingCredentialsReader(Protocol):
    def get_credentials_json(self, *, workspace_id: str, binding_id: str) -> str | None: ...


class SnowindCredentialUnavailableError(Exception):
    def __init__(self) -> None:
        super().__init__("SnoWind credential is unavailable")


class SnowindCredentialGateway:
    def __init__(self, *, bindings: SnowindBindingCredentialsReader) -> None:
        self._bindings = bindings

    def resolve(self, *, workspace_id: str, credential_id: str) -> SnowindCredentials:
        raw = self._bindings.get_credentials_json(workspace_id=workspace_id, binding_id=credential_id)
        if not raw:
            raise SnowindCredentialUnavailableError()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as error:
            raise SnowindCredentialUnavailableError() from error
        if not isinstance(payload, dict):
            raise SnowindCredentialUnavailableError()
        auth_type = payload.get("auth_type")
        config = payload.get("config")
        if not isinstance(auth_type, str) or not isinstance(config, dict):
            raise SnowindCredentialUnavailableError()
        encrypted_key = config.get("api_key")
        base_url = config.get("base_url")
        email = config.get("email")
        if not isinstance(encrypted_key, str) or not isinstance(base_url, str):
            raise SnowindCredentialUnavailableError()
        try:
            api_key = encrypter.decrypt_token(workspace_id, encrypted_key)
        except Exception as error:
            raise SnowindCredentialUnavailableError() from error
        try:
            validated_auth = SnowindAuthType(auth_type)
        except ValueError as error:
            raise SnowindCredentialUnavailableError() from error
        return SnowindCredentials(
            auth_type=validated_auth,
            base_url=base_url.rstrip("/"),
            api_key=api_key,
            email=email if isinstance(email, str) else None,
        )

    def build_client(self, *, workspace_id: str, credential_id: str) -> SnowindClient:
        return SnowindClient(self.resolve(workspace_id=workspace_id, credential_id=credential_id))
