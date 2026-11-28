from collections import defaultdict


def balance_transfers(result):
    """对账调拨件数：同一批余货调出与调入逐品项相等，且不重复分配。"""
    records = result['records']
    lines = result['transfers']
    per_sku = defaultdict(lambda: {'out': 0, 'into': 0, 'lines': 0})
    for line in lines:
        per_sku[line['sku']]['lines'] += line['units']
    for row in records:
        per_sku[row['sku']]['out'] += row['transfer_out']
        per_sku[row['sku']]['into'] += row['transfer_in']
    sku_balance = [
        {'sku': sku, 'transferred_out': totals['out'], 'transferred_in': totals['into'],
         'line_units': totals['lines'],
         'balanced': totals['out'] == totals['into'] == totals['lines']}
        for sku, totals in sorted(per_sku.items())
    ]
    suppliers_hold = all(
        row['kept_after_transfer'] >= row['requirement']
        for row in records
        if row['transfer_out']
    )
    within_surplus = all(row['transfer_out'] <= row['transferable'] for row in records)
    return {
        'sku_balance': sku_balance,
        'suppliers_hold_requirement': suppliers_hold,
        'surplus_not_double_allocated': within_surplus,
        'transfer_units': sum(line['units'] for line in lines),
        'balanced': all(row['balanced'] for row in sku_balance) and suppliers_hold and within_surplus,
    }
