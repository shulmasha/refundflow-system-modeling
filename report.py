"""Local metrics report (models/monitoring.json). Run after demo.py.

A zero in an anomaly counter is not a proof of safety: it only says that
the measured data, for the scenarios that were actually run, showed no
violation. See reports/monitoring-and-change-impact.md.
"""
from pathlib import Path
from store import connect


def event_counts(db):
    return {row['event_type']: row['n'] for row in db.execute(
        'SELECT event_type, COUNT(*) AS n FROM events '
        'GROUP BY event_type ORDER BY event_type')}


def refunds_without_audit(db):
    """R5: every refund must have a refund_committed event."""
    return [row['request_id'] for row in db.execute(
        "SELECT r.request_id FROM refunds r WHERE NOT EXISTS ("
        " SELECT 1 FROM events e WHERE e.request_id = r.request_id"
        " AND e.event_type = 'refund_committed') ORDER BY r.request_id")]


def orders_with_multiple_refunds(db):
    """R4: at most one refund per order_id."""
    return [row['order_id'] for row in db.execute(
        'SELECT order_id FROM refunds GROUP BY order_id '
        'HAVING COUNT(*) > 1 ORDER BY order_id')]


def requests_in_doubt(db):
    """R7: requests still UNKNOWN or EXECUTING need manual clarification."""
    return [row['request_id'] for row in db.execute(
        "SELECT request_id FROM requests "
        "WHERE state IN ('UNKNOWN', 'EXECUTING') ORDER BY request_id")]


def build_report(db):
    return dict(
        event_counts=event_counts(db),
        refunds=db.execute('SELECT COUNT(*) FROM refunds').fetchone()[0],
        refunds_without_audit=refunds_without_audit(db),
        orders_with_multiple_refunds=orders_with_multiple_refunds(db),
        requests_in_doubt=requests_in_doubt(db),
    )


if __name__ == '__main__':
    path = Path('demo.db')
    if not path.exists():
        raise SystemExit('Run python demo.py first.')
    db = connect(path)
    report = build_report(db)
    db.close()
    for event_type, n in report['event_counts'].items():
        print(event_type, n)
    print('refunds:', report['refunds'])
    print('refunds without refund_committed:', report['refunds_without_audit'])
    print('orders with more than one refund:',
          report['orders_with_multiple_refunds'])
    print('requests still in doubt:', report['requests_in_doubt'])
