"""Specification of supplier agreement validity."""

from datetime import date
from decimal import Decimal

import pytest

from app.domain.agreements import agreement_in_force
from app.domain.catalog import Agreement

K_LINE = Agreement(
    supplier="K-Line", active=True, discount_pct=Decimal("8"), end_date=date(2026, 12, 31)
)
MILLET = Agreement(
    supplier="Millet Portes & Fenêtres",
    active=False,
    discount_pct=Decimal("0"),
    end_date=date(2026, 6, 30),
)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 12, 17), True),
        (date(2026, 12, 31), True),
        (date(2027, 1, 1), False),
    ],
)
def test_agreement_is_in_force_until_end_date_included(day, expected):
    assert agreement_in_force(K_LINE, day) is expected


def test_inactive_agreement_is_never_in_force():
    assert agreement_in_force(MILLET, date(2026, 1, 1)) is False


def test_agreement_in_force_rejects_non_date():
    with pytest.raises(TypeError):
        agreement_in_force(K_LINE, "2026-12-17")
