"""Validate SnoWind credentials before persisting an API-key auth binding."""

from http import HTTPStatus
from typing import Never

import httpx

from services.auth.errors import (
    DataSourceApiKeyAuthCredentialValidationError,
    DataSourceApiKeyAuthProviderUnavailableError,
    InvalidDataSourceApiKeyAuthCredentialsError,
)
from services.data_source.entities.api_key_auth import DataSourceApiKeyAuthCredentials
from services.data_source.entities.snowind_import import SnowindAuthType, SnowindCredentials
from services.data_source.snowind.client import SnowindAuthError, SnowindClient, SnowindClientError


class SnowindAuth:
    def __init__(self, credentials: DataSourceApiKeyAuthCredentials):
        auth_type = credentials.auth_type
        if auth_type not in {SnowindAuthType.BEARER.value, SnowindAuthType.PASSWORD.value}:
            raise InvalidDataSourceApiKeyAuthCredentialsError(
                "Invalid auth type, SnoWind auth type must be bearer or password"
            )
        base_url = credentials.options.get("base_url")
        if not isinstance(base_url, str) or not base_url.strip():
            raise InvalidDataSourceApiKeyAuthCredentialsError("SnoWind base_url is required")
        if not credentials.api_key:
            raise InvalidDataSourceApiKeyAuthCredentialsError("No API key or password provided")
        email = credentials.options.get("email")
        if auth_type == SnowindAuthType.PASSWORD.value and (not isinstance(email, str) or not email.strip()):
            raise InvalidDataSourceApiKeyAuthCredentialsError("SnoWind email is required for password auth")
        self._credentials = SnowindCredentials(
            auth_type=SnowindAuthType(auth_type),
            base_url=base_url.strip().rstrip("/"),
            api_key=credentials.api_key,
            email=email.strip() if isinstance(email, str) else None,
        )

    def validate_credentials(self) -> bool:
        client = SnowindClient(self._credentials)
        try:
            client.authenticate()
        except SnowindAuthError as error:
            raise DataSourceApiKeyAuthCredentialValidationError(str(error)) from error
        except SnowindClientError as error:
            self._raise_unavailable(error)
        except httpx.TransportError as error:
            raise DataSourceApiKeyAuthProviderUnavailableError("snowind") from error
        return True

    def _raise_unavailable(self, error: SnowindClientError) -> Never:
        message = str(error)
        if "HTTP 5" in message or str(HTTPStatus.TOO_MANY_REQUESTS) in message:
            raise DataSourceApiKeyAuthProviderUnavailableError("snowind") from error
        raise DataSourceApiKeyAuthCredentialValidationError(message) from error
