"""COGS Excel template generation and upload parsing (openpyxl).

All openpyxl work is CPU-bound and must run via asyncio.to_thread() from
async handlers — the sync functions here are pure and unit-testable.
"""

import io
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

from src.core.exceptions import ExcelParseError

SHEET_NAME = "COGS"
HEADERS = (
    "SKU",
    "Артикул продавца",
    "Название товара",
    "Текущая цена, ₽",
    "Себестоимость, ₽",
    "Порог маржи, %",
)
COL_SKU = 1
COL_OFFER = 2
COL_NAME = 3
COL_PRICE = 4
COL_COST = 5
COL_THRESHOLD = 6


@dataclass(frozen=True, slots=True)
class CogsTemplateRow:
    sku: int
    offer_id: str
    name: str
    current_price: Decimal
    cost_price: Decimal | None
    min_margin_threshold: Decimal


@dataclass(frozen=True, slots=True)
class CogsUpdate:
    sku: int
    cost_price: Decimal | None
    min_margin_threshold: Decimal | None


@dataclass(slots=True)
class ParseSummary:
    updates: list[CogsUpdate] = field(default_factory=list)
    updated_count: int = 0
    empty_rows: int = 0
    format_errors: int = 0
    unknown_skipped: int = 0
    errors: list[str] = field(default_factory=list)


def generate_cogs_template(rows: Iterable[CogsTemplateRow]) -> bytes:
    """Build .xlsx with bold headers; cost/threshold columns prefilled."""
    wb = Workbook()
    ws = wb.active
    if ws is None:
        ws = wb.create_sheet(SHEET_NAME)
    ws.title = SHEET_NAME

    for col, header in enumerate(HEADERS, start=1):
        cell = ws.cell(row=1, column=col, value=header)
        cell.font = Font(bold=True)

    for row_idx, row in enumerate(rows, start=2):
        ws.cell(row=row_idx, column=COL_SKU, value=row.sku)
        ws.cell(row=row_idx, column=COL_OFFER, value=row.offer_id)
        ws.cell(row=row_idx, column=COL_NAME, value=row.name)
        ws.cell(row=row_idx, column=COL_PRICE, value=row.current_price)
        if row.cost_price is not None:
            ws.cell(row=row_idx, column=COL_COST, value=row.cost_price)
        ws.cell(row=row_idx, column=COL_THRESHOLD, value=row.min_margin_threshold)

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def _parse_decimal_cell(raw: object) -> Decimal | None:
    """Return None for empty cell; raise ValueError for invalid/negative later."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError("boolean is not a number")
    if isinstance(raw, int | float):
        return Decimal(str(raw))
    text = str(raw).strip()
    if text == "":
        return None
    normalized = text.replace("\u00a0", "").replace(" ", "").replace(",", ".")
    try:
        value = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"cannot parse number: {raw!r}") from exc
    return value


def _parse_sku(raw: object) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float) and raw.is_integer():
        return int(raw)
    text = str(raw).strip()
    if not text:
        return None
    try:
        return int(Decimal(text))
    except (InvalidOperation, ValueError):
        return None


def parse_cogs_upload(
    data: bytes,
    known_skus: frozenset[int] | set[int],
) -> ParseSummary:
    """Parse uploaded .xlsx and classify rows per AGENT_SPEC §6.2."""
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001 — openpyxl raises many types
        raise ExcelParseError(f"Не удалось открыть файл: {exc}") from exc

    try:
        if SHEET_NAME in wb.sheetnames:
            ws: Worksheet = wb[SHEET_NAME]
        else:
            ws = wb[wb.sheetnames[0]]

        summary = ParseSummary()
        first = True
        for row in ws.iter_rows(min_row=1, values_only=True):
            if first:
                first = False
                # Skip header if first cell looks non-numeric text "SKU"
                if row and str(row[0]).strip().upper() == "SKU":
                    continue
            if not row or all(cell is None or str(cell).strip() == "" for cell in row):
                summary.empty_rows += 1
                continue

            sku = _parse_sku(row[COL_SKU - 1] if len(row) >= COL_SKU else None)
            if sku is None:
                summary.format_errors += 1
                summary.errors.append("строка: не удалось распознать SKU")
                continue
            if sku not in known_skus:
                summary.unknown_skipped += 1
                continue

            cost_raw = row[COL_COST - 1] if len(row) >= COL_COST else None
            threshold_raw = row[COL_THRESHOLD - 1] if len(row) >= COL_THRESHOLD else None

            cost_price: Decimal | None
            try:
                cost_price = _parse_decimal_cell(cost_raw)
            except ValueError as exc:
                summary.format_errors += 1
                summary.errors.append(f"SKU {sku}: {exc}")
                continue

            threshold: Decimal | None
            try:
                threshold = _parse_decimal_cell(threshold_raw)
            except ValueError as exc:
                summary.format_errors += 1
                summary.errors.append(f"SKU {sku}: {exc}")
                continue

            if cost_price is not None and cost_price < 0:
                summary.format_errors += 1
                summary.errors.append(f"SKU {sku}: отрицательная себестоимость ({cost_price})")
                continue
            if threshold is not None and threshold < 0:
                summary.format_errors += 1
                summary.errors.append(f"SKU {sku}: отрицательный порог ({threshold})")
                continue

            if cost_price is None and threshold is None:
                summary.empty_rows += 1
                continue

            summary.updates.append(
                CogsUpdate(sku=sku, cost_price=cost_price, min_margin_threshold=threshold)
            )
            summary.updated_count += 1

        return summary
    finally:
        wb.close()


async def generate_cogs_template_async(
    rows: Iterable[CogsTemplateRow],
) -> bytes:
    import asyncio

    return await asyncio.to_thread(generate_cogs_template, list(rows))


async def parse_cogs_upload_async(
    data: bytes,
    known_skus: frozenset[int] | set[int],
) -> ParseSummary:
    import asyncio

    return await asyncio.to_thread(parse_cogs_upload, data, known_skus)


def format_parse_summary(summary: ParseSummary) -> str:
    lines = [
        f"✅ Обновлено товаров: {summary.updated_count}. "
        f"Пропущено пустых строк: {summary.empty_rows}. "
        f"Ошибок формата: {summary.format_errors}."
    ]
    if summary.unknown_skipped:
        lines.append(f"⏭ Неизвестных SKU пропущено: {summary.unknown_skipped}.")
    if summary.errors:
        lines.append("Ошибки:")
        lines.extend(f"• {err}" for err in summary.errors[:10])
        if len(summary.errors) > 10:
            lines.append(f"… и ещё {len(summary.errors) - 10}")
    lines.append("Пересчитываю прибыль за последние 5 дней...")
    return "\n".join(lines)
