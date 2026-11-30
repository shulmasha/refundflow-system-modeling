from pathlib import Path
from domain import mock_propose, validate
from store import connect
from policy import grant
from workflow import run, reconcile

if __name__ == '__main__':
    path = Path('demo.db')
    if path.exists():
        raise SystemExit('Use a new demo.db or remove the demo file first.')
    db = connect(path)
    low = mock_propose('R1', 'C1', 'O1', 12000)
    high = mock_propose('R2', 'C2', 'O2', 85000)
    print('low:', run(db, low, 100))
    print('repeat:', run(db, low, 101))
    print('high:', run(db, high, 100))
    grant(db, validate(high), 'A2', 'manager-demo', 101)
    print('lost response:', run(db, high, 102, 'A2', True))
    print('reconciled:', reconcile(db, high, 103))
    print('refunds:', db.execute('SELECT COUNT(*) FROM refunds').fetchone()[0])
    db.close()
