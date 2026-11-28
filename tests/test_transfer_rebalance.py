import pytest

from clinicstock.pipeline import run
from clinicstock.transfer_rebalance.contracts import InvalidRow, parse, parse_recount
from clinicstock.transfer_rebalance.service import balance_transfers, evaluate


def position(sku='W1', **changes):
    return dict(sku=sku, store='门诊', on_hand=20, inbound=0, forecast=14, buffer=4,
                validated=True, critical=False, transfer_days=2, purchase_days=1,
                purchasable=True) | changes


def recount(sku='W1', store='门诊', **changes):
    return dict(sku=sku, store=store, day=90, posted=95, counted=10) | changes


def by_store(result):
    return {row['store']: row for row in result['records']}


def test_supplier_keeps_seven_day_forecast_and_buffer_after_transfer_out():
    rows = [position(on_hand=30), position(store='分站', on_hand=0)]
    result = evaluate(rows, as_of=100)
    supplier, receiver = by_store(result)['门诊'], by_store(result)['分站']
    assert supplier['transferable'] == 12 and supplier['transfer_out'] == 12
    assert supplier['kept_after_transfer'] == supplier['requirement'] == 18
    assert receiver['transfer_in'] == 12 and receiver['purchase_gap'] == 6


def test_critical_unpurchasable_store_wins_surplus_over_earlier_stockout():  # TRAP-57
    rows = [
        position(store='东区', on_hand=20, forecast=7, buffer=3),
        position(store='早缺站', on_hand=2, buffer=0, transfer_days=1),
        position(store='关键站', on_hand=6, buffer=0, transfer_days=1, critical=True, purchasable=False, purchase_days=9),
    ]
    result = evaluate(rows, as_of=100)
    early, critical = by_store(result)['早缺站'], by_store(result)['关键站']
    assert early['stockout_day'] < critical['stockout_day']
    assert critical['transfer_in'] == 8 and critical['purchase_gap'] == 0
    assert early['transfer_in'] == 2 and early['purchase_gap'] == 10
    lines = {line['to_store']: line for line in result['transfers']}
    assert lines['关键站']['reason'] == 'CRITICAL_NO_TIMELY_SUPPLY_FIRST'
    assert lines['早缺站']['reason'] == 'EARLIEST_STOCKOUT_FIRST'
    assert evaluate(list(reversed(rows)), as_of=100) == result


def test_critical_store_with_timely_purchase_does_not_jump_the_queue():
    rows = [
        position(store='东区', on_hand=20, forecast=7, buffer=3),
        position(store='早缺站', on_hand=2, buffer=0, transfer_days=1),
        position(store='关键站', on_hand=6, buffer=0, transfer_days=1, critical=True),
    ]
    result = evaluate(rows, as_of=100)
    early, critical = by_store(result)['早缺站'], by_store(result)['关键站']
    assert critical['timely_purchase']
    assert early['transfer_in'] == 10 and critical['transfer_in'] == 0


def test_transfer_arriving_after_stockout_cannot_offset_pre_arrival_purchase_gap():  # TRAP-58
    rows = [
        position(store='东区', on_hand=30, forecast=7, buffer=3),
        position(store='分站', on_hand=4, buffer=0, transfer_days=5),
    ]
    receiver = by_store(evaluate(rows, as_of=100))['分站']
    assert receiver['stockout_day'] == 2 and receiver['pre_arrival_gap'] == 6
    assert receiver['transfer_in'] == 4
    assert receiver['purchase_gap'] == receiver['pre_arrival_gap'] == 6


def test_one_surplus_batch_is_never_allocated_twice_and_ledgers_reconcile():  # TRAP-59
    rows = [
        position(store='东区', on_hand=20, forecast=7, buffer=3),
        position(store='甲站', on_hand=0, buffer=0, transfer_days=1),
        position(store='乙站', on_hand=1, buffer=0, transfer_days=1),
    ]
    result = evaluate(rows, as_of=100)
    balance = balance_transfers(result)
    assert balance['balanced'] and balance['suppliers_hold_requirement']
    assert balance['surplus_not_double_allocated']
    mask = balance['sku_balance'][0]
    assert mask['transferred_out'] == mask['transferred_in'] == mask['line_units'] == 10
    assert sum(line['units'] for line in result['transfers']) == 10


def test_late_recount_shrinks_surplus_and_recompute_restores_purchase_gap():  # TRAP-60
    rows = [
        position(store='东区', on_hand=40, forecast=14, buffer=2),
        position(store='分站', on_hand=0, buffer=0, transfer_days=0),
    ]
    before = by_store(evaluate(rows, as_of=100))
    assert before['分站']['transfer_in'] == 14 and before['分站']['purchase_gap'] == 0
    notes = [recount(store='东区', counted=25)]
    after = by_store(evaluate(rows, recounts=notes, as_of=100))
    assert after['东区']['recounted'] and after['东区']['on_hand'] == 25
    assert after['东区']['book_on_hand'] == 40
    assert after['分站']['transfer_in'] == 9
    assert after['分站']['purchase_gap'] == 5
    assert after['东区']['kept_after_transfer'] == after['东区']['requirement']


def test_recount_posted_after_snapshot_does_not_change_current_plan():
    rows = [position(store='东区', on_hand=40, forecast=14, buffer=2)]
    late = recount(store='东区', posted=101, counted=5)
    future_count = recount(store='东区', day=101, counted=5)
    result = evaluate(rows, recounts=[late, future_count], as_of=100)
    assert result['records'][0]['transferable'] == 24
    assert not result['records'][0]['recounted']


def test_unvalidated_position_waits_for_manual_review_without_transfer():
    rows = [position(on_hand=30), position(store='分站', on_hand=0, validated=False)]
    result = evaluate(rows, as_of=100)
    receiver = by_store(result)['分站']
    assert receiver['state'] == '待人工' and receiver['reason'] == 'MANUAL_BASELINE_REVIEW'
    assert receiver['transfer_in'] == 0 and receiver['purchase_gap'] is None
    assert result['transfers'] == []


def test_conflicting_positions_cannot_be_resolved_by_processing_order():
    with pytest.raises(ValueError, match='STOCK_POSITION_CONFLICT'):
        evaluate([position(), position(on_hand=2)], as_of=100)
    assert evaluate([position(), position()], as_of=100)['accepted_count'] == 2


def test_invalid_rows_and_recounts_are_isolated_with_field_codes():
    result = evaluate([position(transfer_days=-1), position(store='分站')],
                      recounts=[recount(counted=-3)], as_of=100)
    assert result['accepted_count'] == 1 and result['rejected_count'] == 2
    fields = {error['field'] for error in result['errors']}
    assert fields == {'transfer_rebalance.transfer_days', 'transfer_rebalance.recounts.counted'}
    with pytest.raises(InvalidRow):
        parse(position(purchasable='是'))
    with pytest.raises(InvalidRow):
        parse_recount(recount(posted='昨晚'))


def test_sample_exercises_two_stores_competing_for_one_surplus_batch():
    plan = run()
    transfer_lines = [row for row in plan['rows'] if row['way'] == '调拨']
    assert plan['metrics']['调拨件数'] == sum(row['units'] for row in transfer_lines) == 51
    mask = {(row['store'], row['units'], row['arrival']) for row in transfer_lines if row['sku'] == 'MASK-15'}
    assert mask == {('东区诊室→北区处置室', 12, 87), ('东区诊室→社区巡诊', 14, 89)}
    stage = {(row['store'], row['sku']): row for row in plan['stages'][4]['records']}
    supplier = stage['东区诊室', 'MASK-15']
    assert supplier['recounted'] and supplier['book_on_hand'] == 55 and supplier['on_hand'] == 40
    assert supplier['kept_after_transfer'] == supplier['requirement']
    critical = stage['北区处置室', 'MASK-15']
    early = stage['社区巡诊', 'MASK-15']
    assert critical['critical'] and not critical['purchasable']
    assert critical['transfer_in'] == 12 and critical['purchase_gap'] == 0
    assert early['stockout_day'] < critical['stockout_day']
    assert early['transfer_in'] == 14
    assert early['purchase_gap'] >= early['pre_arrival_gap'] > 0
    syrn = stage['社区巡诊', 'SYRN-16']
    assert syrn['purchase_gap'] == syrn['pre_arrival_gap'] == 2
    balance = plan['reconciliation']['transfer_balance']
    assert balance['balanced'] and balance['suppliers_hold_requirement']
    purchase = {(row['store'], row['sku']): row for row in plan['stages'][5]['records']}
    for key, row in stage.items():
        assert row['purchase_gap'] == purchase[key]['shortage']
