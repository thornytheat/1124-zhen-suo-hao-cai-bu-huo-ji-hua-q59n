from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from .algorithm import calculate
from .contracts import StockRecount, TransferPosition, InvalidRow, parse, parse_recount


@dataclass(frozen=True, slots=True)
class TransferPositionRejection:
    line: int
    field: str
    code: str


def validate(rows: Iterable[Mapping[str, Any]]) -> tuple[list[TransferPosition], list[TransferPositionRejection]]:
    accepted = []
    rejected = []
    for line, raw in enumerate(rows, 1):
        try:
            accepted.append(parse(raw))
        except InvalidRow as issue:
            rejected.append(TransferPositionRejection(line, issue.field, issue.code))
    return accepted, rejected


def validate_recounts(rows: Iterable[Mapping[str, Any]]) -> tuple[list[StockRecount], list[TransferPositionRejection]]:
    accepted = []
    rejected = []
    for line, raw in enumerate(rows, 1):
        try:
            accepted.append(parse_recount(raw))
        except InvalidRow as issue:
            rejected.append(TransferPositionRejection(line, issue.field, issue.code))
    return accepted, rejected


def evaluate(rows: Iterable[Mapping[str, Any]], recounts: Iterable[Mapping[str, Any]] = (), **options) -> dict:
    """重算库间调拨与剩余采购缺口，逐行隔离字段错误，保留原因码和行号。"""
    accepted, rejected = validate(rows)
    notes, note_rejected = validate_recounts(recounts)
    records, lines = calculate(accepted, notes, **options)
    return {
        'records': records,
        'transfers': lines,
        'accepted_count': len(accepted),
        'rejected_count': len(rejected) + len(note_rejected),
        'errors': [asdict(error) for error in rejected] + [asdict(error) for error in note_rejected],
    }


from .transfer_balance import balance_transfers
