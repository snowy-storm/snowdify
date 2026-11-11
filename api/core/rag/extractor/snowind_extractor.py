"""Extract SnoWind pages, bases, and Office/PDF file pages into RAG documents."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from typing import Any

from sqlalchemy import update

from core.rag.extractor.entity.extract_setting import StoredDocumentExtractionInput
from core.rag.extractor.extractor_base import BaseExtractor
from core.rag.models.document import Document
from extensions.ext_database import db
from models.dataset import Document as DocumentModel
from services.data_source.entities.snowind_import import SnowindPageType
from services.data_source.snowind.client import SnowindClient

logger = logging.getLogger(__name__)


class SnowindExtractor(BaseExtractor):
    def __init__(
        self,
        *,
        client: SnowindClient,
        space_id: str,
        page_id: str,
        page_type: str,
        document_model: StoredDocumentExtractionInput | None = None,
    ) -> None:
        self._client = client
        self._space_id = space_id
        self._page_id = page_id
        self._page_type = SnowindPageType(page_type)
        self._document_model = document_model

    def extract(self) -> list[Document]:
        self.update_last_edited_time(self._document_model)

        if self._page_type is SnowindPageType.BASE:
            text = self._client.get_base_markdown(self._page_id)
            return [Document(page_content=text, metadata=self._metadata())]

        if self._page_type in {SnowindPageType.WORD, SnowindPageType.SPREADSHEET, SnowindPageType.PDF}:
            return self._extract_file_page()

        page = self._client.get_page_markdown(self._page_id)
        title = str(page.get("title") or "Untitled")
        body = page.get("content")
        markdown = body if isinstance(body, str) else ""
        text = f"# {title}\n\n{markdown}".strip() + "\n"
        return [Document(page_content=text, metadata=self._metadata(title=title))]

    def get_last_edited_time(self) -> str | None:
        page = self._client.get_page_info(self._page_id)
        updated_at = page.get("updatedAt")
        return str(updated_at) if updated_at else None

    def update_last_edited_time(self, document_model: StoredDocumentExtractionInput | None) -> None:
        if not document_model:
            return
        last_edited_time = self.get_last_edited_time()
        data_source_info = document_model.data_source_info_dict
        if data_source_info is None:
            return
        data_source_info["last_edited_time"] = last_edited_time
        db.session.execute(
            update(DocumentModel)
            .where(
                DocumentModel.id == document_model.id,
                DocumentModel.tenant_id == document_model.tenant_id,
                DocumentModel.dataset_id == document_model.dataset_id,
            )
            .values({DocumentModel.data_source_info: json.dumps(data_source_info)})
        )
        db.session.commit()

    def _extract_file_page(self) -> list[Document]:
        file_name, content, _mime = self._client.download_page_file(self._page_id)
        suffix = os.path.splitext(file_name)[1] or _default_suffix(self._page_type)
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_file.write(content)
            temp_path = temp_file.name
        try:
            text = _extract_local_file(temp_path, self._page_type, document_model=self._document_model)
        finally:
            try:
                os.unlink(temp_path)
            except OSError:
                logger.warning("Failed to remove temporary SnoWind file %s", temp_path)
        return [Document(page_content=text, metadata=self._metadata(title=file_name))]

    def _metadata(self, *, title: str | None = None) -> dict[str, Any]:
        return {
            "source": "snowind",
            "space_id": self._space_id,
            "page_id": self._page_id,
            "page_type": self._page_type.value,
            "title": title,
        }


def _default_suffix(page_type: SnowindPageType) -> str:
    match page_type:
        case SnowindPageType.PDF:
            return ".pdf"
        case SnowindPageType.WORD:
            return ".docx"
        case SnowindPageType.SPREADSHEET:
            return ".xlsx"
        case _:
            return ".txt"


def _extract_local_file(
    path: str,
    page_type: SnowindPageType,
    *,
    document_model: StoredDocumentExtractionInput | None,
) -> str:
    if page_type is SnowindPageType.PDF:
        from core.rag.extractor.pdf_extractor import PdfExtractor

        return "\n\n".join(doc.page_content for doc in PdfExtractor(path).extract())
    if page_type is SnowindPageType.WORD:
        from core.rag.extractor.word_extractor import WordExtractor

        if document_model is None or not document_model.tenant_id:
            raise ValueError("SnoWind word extraction requires a document tenant_id")
        # WordExtractor persists embedded images under tenant/user UUIDs.
        tenant_id = document_model.tenant_id
        user_id = document_model.id
        try:
            return "\n\n".join(doc.page_content for doc in WordExtractor(path, tenant_id, user_id).extract())
        except Exception:
            db.session.rollback()
            raise
    if page_type is SnowindPageType.SPREADSHEET:
        from core.rag.extractor.excel_extractor import ExcelExtractor

        return "\n\n".join(doc.page_content for doc in ExcelExtractor(path).extract())
    raise ValueError(f"Unsupported SnoWind file page type: {page_type}")
