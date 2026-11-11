"""Unit tests for SnoWind page-type classification helpers."""

from services.data_source.entities.snowind_import import SnowindPageType
from services.data_source.snowind.client import _classify_page


def test_classify_regular_page() -> None:
    page_type, selectable = _classify_page({"isBase": False})
    assert page_type is SnowindPageType.PAGE
    assert selectable is True


def test_classify_base_page() -> None:
    page_type, selectable = _classify_page({"isBase": True})
    assert page_type is SnowindPageType.BASE
    assert selectable is True


def test_classify_file_pages() -> None:
    assert _classify_page({"fileType": "pdf"}) == (SnowindPageType.PDF, True)
    assert _classify_page({"fileType": "word"}) == (SnowindPageType.WORD, True)
    assert _classify_page({"fileType": "spreadsheet"}) == (SnowindPageType.SPREADSHEET, True)


def test_classify_drawing_and_slide_not_selectable() -> None:
    assert _classify_page({"drawingType": "excalidraw"})[1] is False
    assert _classify_page({"fileType": "slide"})[1] is False
