import json
import logging
import time

import click
from celery import shared_task
from sqlalchemy import delete, select

from core.db.session_factory import get_session_maker, session_factory
from core.rag.extractor.notion_extractor import NotionExtractor
from core.rag.extractor.snowind_extractor import SnowindExtractor
from core.rag.index_processor.index_processor import IndexProcessorFactory
from extensions.application_services.data_sources import (
    build_data_source_credentials,
    build_snowind_credential_gateway,
)
from libs.datetime_utils import naive_utc_now
from models.dataset import Dataset, Document, DocumentSegment
from models.enums import IndexingStatus
from services.data_source.entities.snowind_import import SnowindPageType
from services.data_source.snowind.credentials import SnowindCredentialUnavailableError
from services.knowledge.indexing.adapters.execution import build_document_indexing_service
from services.knowledge.indexing.errors import DocumentIsPausedError
from services.knowledge.resource_scope import DatasetRef

logger = logging.getLogger(__name__)


@shared_task(queue="dataset")
def document_indexing_sync_task(dataset_id: str, document_id: str):
    """
    Async update document
    :param dataset_id:
    :param document_id:

    Usage: document_indexing_sync_task.delay(dataset_id, document_id)
    """
    logger.info(click.style(f"Start sync document: {document_id}", fg="green"))
    start_at = time.perf_counter()

    with session_factory.create_session() as session, session.begin():
        document = session.scalar(
            select(Document).where(Document.id == document_id, Document.dataset_id == dataset_id).limit(1)
        )

        if not document:
            logger.info(click.style(f"Document not found: {document_id}", fg="red"))
            return

        if document.indexing_status == IndexingStatus.PARSING:
            logger.info(click.style(f"Document {document_id} is already being processed, skipping", fg="yellow"))
            return

        dataset = session.scalar(select(Dataset).where(Dataset.id == dataset_id).limit(1))
        if not dataset:
            raise Exception("Dataset not found")

        data_source_type = document.data_source_type
        data_source_info = document.data_source_info_dict
        tenant_id = document.tenant_id
        index_type = document.doc_form
        segments = session.scalars(select(DocumentSegment).where(DocumentSegment.document_id == document_id)).all()
        index_node_ids = [segment.index_node_id for segment in segments if segment.index_node_id]

    if data_source_type == "notion_import":
        _sync_notion_document(
            dataset_id=dataset_id,
            document_id=document_id,
            tenant_id=tenant_id,
            index_type=index_type,
            data_source_info=data_source_info,
            index_node_ids=index_node_ids,
            start_at=start_at,
        )
        return

    if data_source_type == "snowind_import":
        _sync_snowind_document(
            dataset_id=dataset_id,
            document_id=document_id,
            tenant_id=tenant_id,
            index_type=index_type,
            data_source_info=data_source_info,
            index_node_ids=index_node_ids,
            start_at=start_at,
        )
        return

    logger.info(click.style(f"Document {document_id} is not a syncable import, skipping", fg="yellow"))


def _sync_notion_document(
    *,
    dataset_id: str,
    document_id: str,
    tenant_id: str,
    index_type: str,
    data_source_info: dict | None,
    index_node_ids: list[str],
    start_at: float,
) -> None:
    if (
        not data_source_info
        or "notion_page_id" not in data_source_info
        or "notion_workspace_id" not in data_source_info
    ):
        raise ValueError("no notion page found")

    workspace_id = data_source_info["notion_workspace_id"]
    page_id = data_source_info["notion_page_id"]
    page_type = data_source_info["type"]
    page_edited_time = data_source_info.get("last_edited_time")
    credential_id = data_source_info.get("credential_id")

    datasource_provider_service = build_data_source_credentials(database_client=get_session_maker()).providers
    credential = datasource_provider_service.get_datasource_credentials(
        tenant_id=tenant_id,
        credential_id=credential_id,
        provider="notion_datasource",
        plugin_id="langgenius/notion_datasource",
    )

    if not credential:
        logger.error(
            "Datasource credential not found for document %s, tenant_id: %s, credential_id: %s",
            document_id,
            tenant_id,
            credential_id,
        )
        _mark_document_error(
            document_id,
            "Datasource credential not found. Please reconnect your Notion workspace.",
        )
        return

    loader = NotionExtractor(
        notion_token_loader=lambda: datasource_provider_service.get_stored_notion_access_token(
            tenant_id=tenant_id, credential_id=credential_id
        ),
        notion_workspace_id=workspace_id,
        notion_obj_id=page_id,
        notion_page_type=page_type,
        notion_access_token=credential.get("integration_secret"),
        tenant_id=tenant_id,
    )

    last_edited_time = loader.get_notion_last_edited_time()
    if last_edited_time == page_edited_time:
        logger.info(click.style(f"Document {document_id} content unchanged, skipping sync", fg="yellow"))
        return

    logger.info(click.style(f"Document {document_id} content changed, starting sync", fg="green"))
    _reindex_document(
        dataset_id=dataset_id,
        document_id=document_id,
        index_type=index_type,
        index_node_ids=index_node_ids,
        last_edited_time=last_edited_time,
        start_at=start_at,
    )


def _sync_snowind_document(
    *,
    dataset_id: str,
    document_id: str,
    tenant_id: str,
    index_type: str,
    data_source_info: dict | None,
    index_node_ids: list[str],
    start_at: float,
) -> None:
    if (
        not data_source_info
        or "snowind_page_id" not in data_source_info
        or "snowind_space_id" not in data_source_info
        or "credential_id" not in data_source_info
    ):
        raise ValueError("no snowind page found")

    page_type_value = data_source_info.get("type")
    try:
        page_type = SnowindPageType(str(page_type_value))
    except ValueError:
        logger.info(click.style(f"Document {document_id} has unsupported SnoWind type, skipping", fg="yellow"))
        return

    if page_type not in {SnowindPageType.PAGE, SnowindPageType.BASE}:
        logger.info(
            click.style(
                f"Document {document_id} is a SnoWind file page ({page_type.value}), skipping update",
                fg="yellow",
            )
        )
        return

    page_edited_time = data_source_info.get("last_edited_time")
    credential_id = str(data_source_info["credential_id"])
    space_id = str(data_source_info["snowind_space_id"])
    page_id = str(data_source_info["snowind_page_id"])

    try:
        client = build_snowind_credential_gateway(database_client=get_session_maker()).build_client(
            workspace_id=tenant_id,
            credential_id=credential_id,
        )
    except SnowindCredentialUnavailableError:
        _mark_document_error(
            document_id,
            "Datasource credential not found. Please reconnect your SnoWind account.",
        )
        return

    loader = SnowindExtractor(
        client=client,
        space_id=space_id,
        page_id=page_id,
        page_type=page_type.value,
    )
    last_edited_time = loader.get_last_edited_time()
    if last_edited_time == page_edited_time:
        logger.info(click.style(f"Document {document_id} content unchanged, skipping sync", fg="yellow"))
        return

    logger.info(click.style(f"Document {document_id} content changed, starting sync", fg="green"))
    _reindex_document(
        dataset_id=dataset_id,
        document_id=document_id,
        index_type=index_type,
        index_node_ids=index_node_ids,
        last_edited_time=last_edited_time,
        start_at=start_at,
    )


def _reindex_document(
    *,
    dataset_id: str,
    document_id: str,
    index_type: str,
    index_node_ids: list[str],
    last_edited_time: str | None,
    start_at: float,
) -> None:
    try:
        indexing_service = build_document_indexing_service(session_factory=session_factory.get_session_maker())
        with session_factory.create_session() as session:
            document = session.scalar(select(Document).where(Document.id == document_id).limit(1))
            if not document:
                logger.warning(click.style(f"Document {document_id} not found during sync", fg="yellow"))
                return

            dataset = session.scalar(select(Dataset).where(Dataset.id == dataset_id).limit(1))
            session.commit()
            if dataset:
                try:
                    index_processor = IndexProcessorFactory(index_type).init_index_processor()
                    index_processor.clean(
                        dataset,
                        index_node_ids,
                        with_keywords=True,
                        delete_child_chunks=True,
                        session=session,
                    )
                    session.commit()
                    logger.info(click.style(f"Cleaned vector index for document {document_id}", fg="green"))
                except Exception:
                    logger.exception("Failed to clean vector index for document %s", document_id)
                    session.rollback()
                    document = session.scalar(select(Document).where(Document.id == document_id).limit(1))
                    if not document:
                        logger.warning(click.style(f"Document {document_id} not found during sync", fg="yellow"))
                        return

            data_source_info = document.data_source_info_dict or {}
            data_source_info["last_edited_time"] = last_edited_time
            document.data_source_info = json.dumps(data_source_info)

            document.indexing_status = IndexingStatus.PARSING
            document.processing_started_at = naive_utc_now()

            segment_delete_stmt = delete(DocumentSegment).where(DocumentSegment.document_id == document_id)
            session.execute(segment_delete_stmt)
            document_refs = [DatasetRef(document.tenant_id, document.dataset_id).document(document.id)]
            session.commit()

            logger.info(click.style(f"Deleted segments for document {document_id}", fg="green"))

            indexing_service.run(document_refs)
        end_at = time.perf_counter()
        logger.info(click.style(f"Sync completed for document {document_id} latency: {end_at - start_at}", fg="green"))
    except DocumentIsPausedError as ex:
        logger.info(click.style(str(ex), fg="yellow"))
    except Exception:
        logger.exception("document_indexing_sync_task failed for document_id: %s", document_id)
        _mark_document_error(document_id, "document sync failed")


def _mark_document_error(document_id: str, error: str) -> None:
    with session_factory.create_session() as session, session.begin():
        document = session.scalar(select(Document).where(Document.id == document_id).limit(1))
        if document:
            document.indexing_status = IndexingStatus.ERROR
            document.error = error
            document.stopped_at = naive_utc_now()
