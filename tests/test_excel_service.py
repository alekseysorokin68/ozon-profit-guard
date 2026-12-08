"""Mandatory Phase 2 tests for excel_service (spec §6.2)."""

import io
from decimal import Decimal

from openpyxl import Workbook, load_workbook
from src.services.excel_service import (
    HEADERS,
    SHEET_NAME,
    CogsTemplateRow,
    format_parse_summary,
    generate_cogs_template,
    parse_cogs_upload,
)


def _sample_rows() -> list[CogsTemplateRow]:
    return [
        CogsTemplateRow(
            sku=101,
            offer_id="ART-1",
            name="Товар 1",
            current_price=Decimal("999.90"),
            cost_price=Decimal("400"),
            min_margin_threshold=Decimal("10.00"),
        ),
        CogsTemplateRow(
            sku=102,
            offer_id="ART-2",
            name="Товар 2",
            current_price=Decimal("500"),
            cost_price=None,
            min_margin_threshold=Decimal("15.00"),
        ),
    ]


def test_generate_template_headers_and_sheet() -> None:
    data = generate_cogs_template(_sample_rows())
    wb = load_workbook(io.BytesIO(data))
    assert SHEET_NAME in wb.sheetnames
    ws = wb[SHEET_NAME]
    headers = [ws.cell(row=1, column=c).value for c in range(1, 7)]
    assert headers == list(HEADERS)
    assert ws.cell(row=1, column=1).font.bold is True
    assert ws.cell(row=2, column=1).value == 101
    assert ws.cell(row=3, column=5).value is None  # empty cost prefilled as None
    wb.close()


def test_parse_happy_path() -> None:
    rows: list[tuple[object, ...]] = [
        (101, "ART-1", "Товар 1", 999.9, 450.5, 10),
        (102, "ART-2", "Товар 2", 500, None, 12.5),
    ]
    data = _build_xlsx(rows)
    summary = parse_cogs_upload(data, known_skus={101, 102})
    assert summary.updated_count == 2
    assert summary.format_errors == 0
    assert summary.unknown_skipped == 0
    by_sku = {u.sku: u for u in summary.updates}
    assert by_sku[101].cost_price == Decimal("450.5")
    assert by_sku[102].cost_price is None
    assert by_sku[102].min_margin_threshold == Decimal("12.5")


def test_parse_comma_decimal() -> None:
    data = _build_xlsx([(101, "A", "N", 100, "450,50", 10)])
    summary = parse_cogs_upload(data, known_skus={101})
    assert summary.format_errors == 0
    assert summary.updates[0].cost_price == Decimal("450.50")


def test_parse_empty_cost_does_not_update_cost() -> None:
    data = _build_xlsx([(101, "A", "N", 100, None, 10)])
    summary = parse_cogs_upload(data, known_skus={101})
    # threshold present → row is an update with cost_price=None
    assert summary.updates[0].cost_price is None
    assert summary.updates[0].min_margin_threshold == Decimal("10")


def test_parse_both_empty_counts_as_empty_row() -> None:
    data = _build_xlsx([(101, "A", "N", 100, None, None)])
    summary = parse_cogs_upload(data, known_skus={101})
    assert summary.updated_count == 0
    assert summary.empty_rows >= 1


def test_parse_negative_cost_is_format_error() -> None:
    data = _build_xlsx([(101, "A", "N", 100, -5, 10)])
    summary = parse_cogs_upload(data, known_skus={101})
    assert summary.format_errors == 1
    assert summary.updated_count == 0
    assert any("отрицатель" in e for e in summary.errors)


def test_parse_unknown_sku_skipped() -> None:
    data = _build_xlsx([(999, "X", "Unknown", 100, 50, 10)])
    summary = parse_cogs_upload(data, known_skus={101})
    assert summary.unknown_skipped == 1
    assert summary.updated_count == 0


def test_format_parse_summary_message() -> None:
    data = _build_xlsx(
        [
            (101, "A", "N", 100, 50, 10),
            (999, "X", "U", 100, 10, 10),
        ]
    )
    summary = parse_cogs_upload(data, known_skus={101})
    text = format_parse_summary(summary)
    assert "Обновлено товаров: 1" in text
    assert "Ошибок формата: 0" in text
    assert "Неизвестных SKU" in text
    assert "Пересчитываю прибыль" in text


def _build_xlsx(rows: list[tuple[object, ...]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    if ws is None:
        ws = wb.create_sheet(SHEET_NAME)
    ws.title = SHEET_NAME
    for col, header in enumerate(HEADERS, start=1):
        ws.cell(row=1, column=col, value=header)
    for idx, row in enumerate(rows, start=2):
        for col, value in enumerate(row, start=1):
            if value is None:
                ws.cell(row=idx, column=col, value=None)
            elif isinstance(value, bool):
                ws.cell(row=idx, column=col, value=str(value))
            elif isinstance(value, int | float | str):
                ws.cell(row=idx, column=col, value=value)
            else:
                ws.cell(row=idx, column=col, value=str(value))
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
