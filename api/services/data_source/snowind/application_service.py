"""Application service for listing and previewing importable SnoWind pages."""

from typing import Protocol

from machinery.context import RequestContext
from services.data_source.entities.snowind_import import (
    SnowindImportPage,
    SnowindImportResult,
    SnowindImportSpace,
    SnowindPageType,
    SnowindPreviewResult,
    SnowindSpaceNode,
)
from services.data_source.snowind.client import SnowindClient, SnowindClientError
from services.data_source.snowind.credentials import (
    SnowindCredentialGateway,
    SnowindCredentialUnavailableError,
)
from services.knowledge.dataset_access import DatasetAccess
from services.knowledge.resource_scope import DatasetRef


class SnowindDocumentBindingReader(Protocol):
    def list_bound_snowind_page_ids(self, dataset_ref: DatasetRef) -> frozenset[str]: ...


class SnowindDatasetReader(Protocol):
    def is_snowind_dataset(self, dataset_ref: DatasetRef) -> bool: ...


class SnowindImportError(Exception):
    """Base class for framework-neutral SnoWind import failures."""


class DatasetIsNotSnowindSourceError(SnowindImportError):
    def __init__(self) -> None:
        super().__init__("Dataset is not snowind type")


class SnowindImportApplicationService:
    def __init__(
        self,
        *,
        dataset_access: DatasetAccess,
        datasets: SnowindDatasetReader,
        documents: SnowindDocumentBindingReader,
        credentials: SnowindCredentialGateway,
    ) -> None:
        self._dataset_access = dataset_access
        self._datasets = datasets
        self._documents = documents
        self._credentials = credentials

    def list_pages(
        self,
        context: RequestContext,
        *,
        credential_id: str,
        dataset_id: str | None = None,
    ) -> SnowindImportResult:
        bound_page_ids: frozenset[str] = frozenset()
        if dataset_id is not None:
            dataset = self._dataset_access.require_accessible(context, dataset_id)
            dataset_ref = DatasetRef(dataset.workspace_id, dataset.id)
            if not self._datasets.is_snowind_dataset(dataset_ref):
                raise DatasetIsNotSnowindSourceError()
            bound_page_ids = self._documents.list_bound_snowind_page_ids(dataset_ref)

        client = self._client(context.active_workspace_id, credential_id)
        try:
            spaces = client.list_spaces_with_pages()
        except SnowindClientError as error:
            raise SnowindCredentialUnavailableError() from error
        return SnowindImportResult(
            spaces=tuple(_to_import_space(space, bound_page_ids) for space in spaces),
        )

    def preview_page(
        self,
        context: RequestContext,
        *,
        credential_id: str,
        page_id: str,
        page_type: SnowindPageType,
    ) -> SnowindPreviewResult:
        client = self._client(context.active_workspace_id, credential_id)
        try:
            if page_type is SnowindPageType.BASE:
                content = client.get_base_markdown(page_id)
                page = client.get_page_info(page_id)
                return SnowindPreviewResult(
                    content=content,
                    page_type=page_type,
                    title=str(page.get("title") or "Untitled"),
                )
            if page_type in {SnowindPageType.WORD, SnowindPageType.SPREADSHEET, SnowindPageType.PDF}:
                page = client.get_page_info(page_id)
                file_name, content, mime_type = client.download_page_file(page_id)
                return SnowindPreviewResult(
                    content=(
                        f"File: {file_name}\n"
                        f"Type: {page_type.value}\n"
                        f"Size: {len(content)} bytes"
                    ),
                    page_type=page_type,
                    title=str(page.get("title") or file_name),
                    file_name=file_name,
                    mime_type=mime_type,
                    file_size=len(content),
                )
            page = client.get_page_markdown(page_id)
            title = str(page.get("title") or "Untitled")
            body = page.get("content")
            markdown = body if isinstance(body, str) else ""
            content = f"# {title}\n\n{markdown}".strip() + "\n"
            return SnowindPreviewResult(content=content, page_type=page_type, title=title)
        except SnowindClientError as error:
            raise SnowindCredentialUnavailableError() from error

    def _client(self, workspace_id: str, credential_id: str) -> SnowindClient:
        return self._credentials.build_client(workspace_id=workspace_id, credential_id=credential_id)


def _to_import_space(space: SnowindSpaceNode, bound_page_ids: frozenset[str]) -> SnowindImportSpace:
    return SnowindImportSpace(
        space_id=space.space_id,
        space_name=space.space_name,
        pages=tuple(
            SnowindImportPage(
                page_id=page.page_id,
                page_name=page.page_name,
                parent_id=page.parent_id,
                space_id=page.space_id,
                page_type=page.page_type,
                has_children=page.has_children,
                updated_at=page.updated_at,
                selectable=page.selectable,
                is_bound=page.page_id in bound_page_ids,
            )
            for page in space.pages
        ),
    )
