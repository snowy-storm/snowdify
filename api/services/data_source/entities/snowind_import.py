"""Framework-neutral values used by SnoWind import use cases."""

from dataclasses import dataclass
from enum import StrEnum


class SnowindPageType(StrEnum):
    PAGE = "page"
    BASE = "base"
    WORD = "word"
    SPREADSHEET = "spreadsheet"
    PDF = "pdf"


class SnowindAuthType(StrEnum):
    BEARER = "bearer"
    PASSWORD = "password"


@dataclass(frozen=True, slots=True)
class SnowindCredentials:
    auth_type: SnowindAuthType
    base_url: str
    api_key: str
    email: str | None = None


@dataclass(frozen=True, slots=True)
class SnowindPageNode:
    page_id: str
    page_name: str
    parent_id: str | None
    space_id: str
    page_type: SnowindPageType
    has_children: bool
    updated_at: str | None
    selectable: bool


@dataclass(frozen=True, slots=True)
class SnowindSpaceNode:
    space_id: str
    space_name: str
    pages: tuple[SnowindPageNode, ...]


@dataclass(frozen=True, slots=True)
class SnowindImportPage:
    page_id: str
    page_name: str
    parent_id: str | None
    space_id: str
    page_type: SnowindPageType
    has_children: bool
    updated_at: str | None
    selectable: bool
    is_bound: bool


@dataclass(frozen=True, slots=True)
class SnowindImportSpace:
    space_id: str
    space_name: str
    pages: tuple[SnowindImportPage, ...]


@dataclass(frozen=True, slots=True)
class SnowindImportResult:
    spaces: tuple[SnowindImportSpace, ...]


@dataclass(frozen=True, slots=True)
class SnowindPreviewResult:
    content: str
    page_type: SnowindPageType
    title: str
    file_name: str | None = None
    mime_type: str | None = None
    file_size: int | None = None
