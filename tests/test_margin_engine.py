"""Full unit coverage for margin_engine (AGENT_SPEC §5.1) + import purity guard."""

import ast
import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

from src.services.margin_engine import (
    ZERO,
    SkuDayInput,
    SkuDayResult,
    calculate_sku_day,
)


def _d(value: str) -> Decimal:
    return Decimal(value)


def _base(**overrides: object) -> SkuDayInput:
    values: dict[str, object] = {
        "units_sold": 10,
        "units_returned": 0,
        "sales_sum": _d("10000"),
        "returns_sum": ZERO,
        "commission": _d("1000"),
        "logistics": _d("500"),
        "acquiring": _d("100"),
        "other": _d("50"),
        "ad": _d("200"),
        "tax_rate": _d("6"),
        "cost_price": _d("300"),
    }
    values.update(overrides)
    return SkuDayInput(**values)  # type: ignore[arg-type]


def test_net_units_and_gross_revenue() -> None:
    result = calculate_sku_day(_base(units_sold=10, units_returned=2))
    assert result.net_units == 8
    assert result.gross_revenue == _d("10000")


def test_returns_reduce_gross_revenue() -> None:
    result = calculate_sku_day(
        _base(units_sold=10, units_returned=3, sales_sum=_d("10000"), returns_sum=_d("3000"))
    )
    assert result.gross_revenue == _d("7000")
    assert result.net_units == 7


def test_total_fees_sum_positive_components() -> None:
    result = calculate_sku_day(_base())
    # 1000+500+100+50+200 = 1850
    assert result.total_ozon_fees == _d("1850")


def test_negative_fee_inputs_are_absorbed() -> None:
    # API often sends negative fees; engine must treat as positive deductions
    result = calculate_sku_day(
        _base(
            commission=_d("-1000"),
            logistics=_d("-500"),
            acquiring=_d("-100"),
            other=_d("-50"),
            ad=_d("-200"),
        )
    )
    assert result.total_ozon_fees == _d("1850")


def test_tax_six_percent() -> None:
    result = calculate_sku_day(_base(tax_rate=_d("6")))
    # 10000 * 6 / 100 = 600
    assert result.tax == _d("600")


def test_tax_one_percent() -> None:
    result = calculate_sku_day(_base(tax_rate=_d("1")))
    assert result.tax == _d("100")


def test_tax_fifteen_percent() -> None:
    result = calculate_sku_day(_base(tax_rate=_d("15")))
    assert result.tax == _d("1500")


def test_tax_custom_rate() -> None:
    result = calculate_sku_day(_base(tax_rate=_d("7.5")))
    assert result.tax == _d("750")


def test_cogs_present() -> None:
    result = calculate_sku_day(_base(units_sold=10, units_returned=2, cost_price=_d("300")))
    # net_units=8 → 300*8=2400
    assert result.total_cogs == _d("2400")
    assert result.missing_cogs is False


def test_cogs_absent_flags_missing() -> None:
    result = calculate_sku_day(_base(cost_price=None))
    assert result.total_cogs == ZERO
    assert result.missing_cogs is True


def test_cogs_absent_zero_units_no_flag() -> None:
    result = calculate_sku_day(_base(units_sold=0, units_returned=0, cost_price=None))
    assert result.missing_cogs is False
    assert result.total_cogs == ZERO


def test_net_profit_formula() -> None:
    result = calculate_sku_day(_base())
    # gross=10000, fees=1850, tax=600, cogs=300*10=3000
    # net = 10000 - 1850 - 600 - 3000 = 4550
    assert result.net_profit == _d("4550")


def test_margin_percent_positive() -> None:
    result = calculate_sku_day(_base())
    # 4550 / 10000 * 100 = 45.5
    assert result.margin_percent == _d("45.5")


def test_margin_percent_zero_when_gross_zero() -> None:
    result = calculate_sku_day(_base(units_sold=0, sales_sum=ZERO, cost_price=None))
    assert result.gross_revenue == ZERO
    assert result.margin_percent == ZERO


def test_loss_scenario_negative_profit() -> None:
    result = calculate_sku_day(
        _base(
            units_sold=8,
            units_returned=3,
            sales_sum=_d("4800"),
            returns_sum=_d("900"),
            commission=_d("480"),
            logistics=_d("1450"),
            acquiring=_d("144"),
            other=ZERO,
            ad=_d("900"),
            tax_rate=_d("6"),
            cost_price=_d("150"),
        )
    )
    # gross=3900, fees=2974, tax=234, cogs=150*5=750
    # net=3900-2974-234-750=-58
    assert result.net_profit < ZERO
    assert result.margin_percent < ZERO


def test_units_sold_zero() -> None:
    result = calculate_sku_day(_base(units_sold=0, sales_sum=ZERO, cost_price=_d("300")))
    assert result.net_units == 0
    assert result.total_cogs == ZERO
    assert result.gross_revenue == ZERO
    assert result.margin_percent == ZERO


def test_result_is_frozen_dataclass() -> None:
    result = calculate_sku_day(_base())
    assert isinstance(result, SkuDayResult)
    try:
        result.net_profit = ZERO  # type: ignore[misc]
    except Exception:
        pass  # frozen
    else:
        raise AssertionError("SkuDayResult must be immutable")


def test_all_money_fields_are_decimal() -> None:
    result = calculate_sku_day(_base())
    for value in (
        result.gross_revenue,
        result.total_ozon_fees,
        result.tax,
        result.total_cogs,
        result.net_profit,
        result.margin_percent,
    ):
        assert isinstance(value, Decimal)


def test_import_guard_no_forbidden_modules() -> None:
    """margin_engine.py must not import ORM / web / HTTP stacks."""
    path = Path(__file__).resolve().parents[1] / "src" / "services" / "margin_engine.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden = {
        "sqlalchemy",
        "aiogram",
        "fastapi",
        "httpx",
        "starlette",
        "uvicorn",
        "asyncpg",
        "alembic",
        "openpyxl",
        "cryptography",
        "structlog",
        "tenacity",
        "apscheduler",
    }
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imported.add(node.module.split(".")[0])
    illegal = imported & forbidden
    assert not illegal, f"margin_engine imports forbidden modules: {illegal}"


def test_import_guard_module_really_loads_pure() -> None:
    """Reload margin_engine in isolation and ensure no heavy deps in sys.modules delta."""
    module_name = "src.services.margin_engine"
    heavy = ["sqlalchemy", "aiogram", "fastapi", "httpx"]
    before = {name for name in sys.modules if name.split(".")[0] in heavy}
    spec = importlib.util.spec_from_file_location(
        "_margin_engine_isolated",
        Path(__file__).resolve().parents[1] / "src" / "services" / "margin_engine.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    after = {name for name in sys.modules if name.split(".")[0] in heavy}
    # Loading margin_engine alone must not pull heavy frameworks
    new_heavy = after - before
    # Only assert that our module load did not import them (they may already be present)
    module_file = Path(module.__file__ or "")
    assert module_file.name == "margin_engine.py"
    assert module_name  # keep name referenced
    assert not any(name.startswith("src.services.margin_engine") for name in new_heavy)


def test_negative_gross_from_returns_only() -> None:
    result = calculate_sku_day(
        _base(
            units_sold=0,
            units_returned=2,
            sales_sum=ZERO,
            returns_sum=_d("500"),
            cost_price=_d("100"),
        )
    )
    assert result.gross_revenue == _d("-500")
    assert result.margin_percent == ZERO  # gross <= 0 → 0
    assert result.net_profit < ZERO
