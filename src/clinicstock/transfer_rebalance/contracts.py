from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import math
from typing import Any


class InvalidRow(ValueError):
    def __init__(self, field: str, code: str):
        super().__init__(f'{field}: {code}')
        self.field = field
        self.code = code


def number(row: Mapping, key: str, low: float, high: float, field: str) -> float:
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise InvalidRow(field, 'EXPECTED_NUMBER')
    if not low <= value <= high or not math.isfinite(value):
        raise InvalidRow(field, 'OUT_OF_RANGE')
    return float(value)


def integer(row: Mapping, key: str, low: int, high: int, field: str) -> int:
    value = row.get(key)
    if type(value) is not int:
        raise InvalidRow(field, 'EXPECTED_INTEGER')
    if not low <= value <= high:
        raise InvalidRow(field, 'OUT_OF_RANGE')
    return value


def text(row: Mapping, key: str, field: str) -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip():
        raise InvalidRow(field, 'EXPECTED_NONEMPTY_TEXT')
    if len(value.strip()) > 80:
        raise InvalidRow(field, 'TEXT_TOO_LONG')
    return value.strip()


def flag(row: Mapping, key: str, field: str) -> bool:
    value = row.get(key)
    if type(value) is not bool:
        raise InvalidRow(field, 'EXPECTED_FLAG')
    return value


@dataclass(frozen=True, slots=True)
class TransferPosition:
    sku: str
    store: str
    on_hand: int
    inbound: int
    forecast: float
    buffer: int
    validated: bool
    critical: bool
    transfer_days: int
    purchase_days: int
    purchasable: bool


@dataclass(frozen=True, slots=True)
class StockRecount:
    sku: str
    store: str
    day: int
    posted: int
    counted: int


def parse(values: Mapping[str, Any]) -> TransferPosition:
    if not isinstance(values, Mapping):
        raise InvalidRow('transfer_rebalance', 'EXPECTED_OBJECT')
    sku = text(values, 'sku', 'transfer_rebalance.sku')
    store = text(values, 'store', 'transfer_rebalance.store')
    on_hand = integer(values, 'on_hand', 0, 100000, 'transfer_rebalance.on_hand')
    inbound = integer(values, 'inbound', 0, 100000, 'transfer_rebalance.inbound')
    forecast = number(values, 'forecast', 0, 100000, 'transfer_rebalance.forecast')
    buffer = integer(values, 'buffer', 0, 100000, 'transfer_rebalance.buffer')
    validated = flag(values, 'validated', 'transfer_rebalance.validated')
    critical = flag(values, 'critical', 'transfer_rebalance.critical')
    transfer_days = integer(values, 'transfer_days', 0, 30, 'transfer_rebalance.transfer_days')
    purchase_days = integer(values, 'purchase_days', 0, 30, 'transfer_rebalance.purchase_days')
    purchasable = flag(values, 'purchasable', 'transfer_rebalance.purchasable')
    return TransferPosition(
        sku=sku,
        store=store,
        on_hand=on_hand,
        inbound=inbound,
        forecast=forecast,
        buffer=buffer,
        validated=validated,
        critical=critical,
        transfer_days=transfer_days,
        purchase_days=purchase_days,
        purchasable=purchasable,
    )


def parse_recount(values: Mapping[str, Any]) -> StockRecount:
    if not isinstance(values, Mapping):
        raise InvalidRow('transfer_rebalance.recounts', 'EXPECTED_OBJECT')
    sku = text(values, 'sku', 'transfer_rebalance.recounts.sku')
    store = text(values, 'store', 'transfer_rebalance.recounts.store')
    day = integer(values, 'day', 0, 10000000, 'transfer_rebalance.recounts.day')
    posted = integer(values, 'posted', 0, 10000000, 'transfer_rebalance.recounts.posted')
    counted = integer(values, 'counted', 0, 100000, 'transfer_rebalance.recounts.counted')
    return StockRecount(sku=sku, store=store, day=day, posted=posted, counted=counted)
