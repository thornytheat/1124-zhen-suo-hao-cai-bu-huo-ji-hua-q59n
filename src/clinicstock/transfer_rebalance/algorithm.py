from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict
from math import ceil, floor


def latest_recounts(recounts, as_of):
    """晚到的盘点记录按库品对覆盖账面，快照后过账或盘点的不参与本次重算。"""
    latest = {}
    for note in recounts:
        if note.day > as_of or note.posted > as_of:
            continue
        key = note.sku, note.store
        if key not in latest or (note.posted, note.day) >= (latest[key].posted, latest[key].day):
            latest[key] = note
    return latest


def position_profile(row, on_hand):
    requirement = ceil(row.forecast) + row.buffer
    daily = row.forecast / 7
    shortage = max(0, requirement - on_hand - row.inbound)
    stockout = floor((on_hand + row.inbound) / daily) if daily > 0 and shortage else None
    timely = row.purchasable and stockout is not None and row.purchase_days <= stockout
    pre_arrival_gap = max(0, ceil(daily * row.transfer_days) - on_hand - row.inbound) if shortage else 0
    return {
        'requirement': requirement,
        'shortage': shortage,
        'stockout_day': stockout,
        'timely_purchase': timely,
        'pre_arrival_gap': pre_arrival_gap,
        'transferable': max(0, on_hand - requirement),
        'transferable_need': max(0, shortage - pre_arrival_gap),
    }


def receiver_rank(draft, key):
    protected = draft[key]['row'].critical and not draft[key]['timely_purchase']
    stockout = draft[key]['stockout_day']
    return (not protected, stockout if stockout is not None else 10**9, key[1])


def allocate_sku(keys, draft, as_of):
    suppliers = sorted((key for key in keys if draft[key]['transferable']),
                       key=lambda key: (-draft[key]['transferable'], key[1]))
    receivers = sorted((key for key in keys if draft[key]['transferable_need']),
                       key=lambda key: receiver_rank(draft, key))
    remaining = {key: draft[key]['transferable'] for key in suppliers}
    lines = []
    for key in receivers:
        needed = draft[key]['transferable_need']
        protected = draft[key]['row'].critical and not draft[key]['timely_purchase']
        for source in suppliers:
            if not needed:
                break
            given = min(remaining[source], needed)
            if not given:
                continue
            remaining[source] -= given
            needed -= given
            draft[source]['transfer_out'] += given
            draft[key]['transfer_in'] += given
            lines.append({'sku': key[0], 'from_store': source[1], 'to_store': key[1], 'units': given,
                          'arrival_day': as_of + draft[key]['row'].transfer_days,
                          'reason': 'CRITICAL_NO_TIMELY_SUPPLY_FIRST' if protected else 'EARLIEST_STOCKOUT_FIRST'})
    return lines


def disposition(draft):
    if draft['shortage'] is None:
        return '待人工', 'MANUAL_BASELINE_REVIEW'
    if draft['transfer_out']:
        return '调出余货', 'TRANSFER_OUT'
    if draft['transfer_in'] and draft['purchase_gap']:
        return '调入兼购', 'TRANSFER_IN_PARTIAL_PURCHASE'
    if draft['transfer_in']:
        return '调入补足', 'TRANSFER_IN_COVERS'
    if draft['shortage']:
        return '采购补缺', 'PURCHASE_ONLY'
    if draft['transferable']:
        return '余货可调', 'SURPLUS_AVAILABLE'
    return '自足', 'BALANCED'


def calculate(records, recounts=(), *, as_of):
    if type(as_of) is not int or as_of < 0:
        raise ValueError('INVALID_REBALANCE_SNAPSHOT')
    indexed = {}
    for row in records:
        key = row.sku, row.store
        if key in indexed and indexed[key] != row:
            raise ValueError(f'STOCK_POSITION_CONFLICT:{key}')
        indexed[key] = row
    recounted = latest_recounts(recounts, as_of)
    draft = {}
    for key, row in indexed.items():
        note = recounted.get(key)
        on_hand = note.counted if note else row.on_hand
        profile = position_profile(row, on_hand) if row.validated else {
            'requirement': None, 'shortage': None, 'stockout_day': None, 'timely_purchase': False,
            'pre_arrival_gap': None, 'transferable': 0, 'transferable_need': 0,
        }
        draft[key] = {'row': row, 'on_hand': on_hand, 'recounted': note is not None,
                      'transfer_in': 0, 'transfer_out': 0, **profile}
    groups = defaultdict(list)
    for key in draft:
        groups[key[0]].append(key)
    lines = []
    for sku in sorted(groups):
        lines.extend(allocate_sku(groups[sku], draft, as_of))
    records = []
    for key in sorted(draft):
        item = draft[key]
        shortage = item['shortage']
        item['purchase_gap'] = None if shortage is None else shortage - item['transfer_in']
        state, reason = disposition(item)
        records.append(asdict(item['row']) | {
            'book_on_hand': item['row'].on_hand,
            'on_hand': item['on_hand'],
            'recounted': item['recounted'],
            'requirement': item['requirement'],
            'shortage': shortage,
            'stockout_day': item['stockout_day'],
            'timely_purchase': item['timely_purchase'],
            'pre_arrival_gap': item['pre_arrival_gap'],
            'transferable': item['transferable'],
            'transfer_in': item['transfer_in'],
            'transfer_out': item['transfer_out'],
            'kept_after_transfer': item['on_hand'] - item['transfer_out'],
            'purchase_gap': item['purchase_gap'],
            'state': state,
            'reason': reason,
        })
    return records, lines
