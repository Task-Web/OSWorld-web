"""Preserve entered money text; optional numeric interpretation never blocks saving."""

from copy import deepcopy
from decimal import Decimal, InvalidOperation


def cents_from_text(value):
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or (
            not amount.is_zero() and not -20 <= amount.adjusted() <= 12
        ):
            return None
        number = amount * 100
        if not number.is_finite() or number != number.to_integral_value():
            return None
        return int(number)
    except (ArithmeticError, InvalidOperation, ValueError, TypeError):
        return None


def money_fields(data, text_key="amount", cents_key="cents"):
    result = deepcopy(data)
    if text_key in result:
        result[cents_key] = cents_from_text(result[text_key])
    return result


def allocation_rows(rows):
    return [
        money_fields(row) if isinstance(row, dict) else deepcopy(row) for row in rows
    ]
