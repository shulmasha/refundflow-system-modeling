import sqlite3
from domain import action_hash

SCHEMA = '''
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY, action_hash TEXT NOT NULL,
    state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS approvals (
    approval_id TEXT PRIMARY KEY, action_hash TEXT NOT NULL,
    approver_id TEXT NOT NULL, issued_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS refunds (
    request_id TEXT PRIMARY KEY, order_id TEXT UNIQUE NOT NULL,
    action_hash TEXT NOT NULL, receipt_id TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    request_id TEXT NOT NULL, event_type TEXT NOT NULL,
    event_time INTEGER NOT NULL);
'''

def connect(path='demo.db'):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db

def lookup(db, req):
    row = db.execute('SELECT * FROM requests WHERE request_id=?',
                     (req.request_id,)).fetchone()
    if row and row['action_hash'] != action_hash(req):
        raise ValueError('request_id conflict')
    return row

def register(db, req, now):
    row = lookup(db, req)
    if row is None:
        with db:
            db.execute('INSERT INTO requests VALUES (?,?,?)',
                       (req.request_id, action_hash(req), 'RECEIVED'))
            db.execute('INSERT INTO events VALUES (?,?,?)',
                       (req.request_id, 'received', now))
    return lookup(db, req)['state']

def set_state(db, req, state, now):
    with db:
        cur = db.execute('UPDATE requests SET state=? WHERE request_id=?',
                         (state, req.request_id))
        if cur.rowcount != 1:
            # Trap fixed: without this, an event about a state that no
            # request holds would be written (evidence without a fact).
            raise ValueError('unknown request')
        db.execute('INSERT INTO events VALUES (?,?,?)',
                   (req.request_id, state.lower(), now))

def receipt(db, req):
    row = db.execute('SELECT * FROM refunds WHERE request_id=?',
                     (req.request_id,)).fetchone()
    if row and row['action_hash'] != action_hash(req):
        raise ValueError('receipt conflict')
    return row
