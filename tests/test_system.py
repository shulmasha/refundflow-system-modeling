import unittest
from domain import mock_propose, validate, action_hash
from policy import decide, grant
from store import connect
from workflow import run, reconcile
from gateway import execute, Denied
from simulate import simulate

class SystemTests(unittest.TestCase):
    def setUp(self):
        self.db = connect(':memory:')
        self.low = mock_propose('R1', 'C1', 'O1', 12000)
        self.high = mock_propose('R2', 'C2', 'O2', 85000)

    def tearDown(self):
        self.db.close()

    def count(self):
        return self.db.execute('SELECT COUNT(*) FROM refunds').fetchone()[0]

    def test_invalid(self):
        for raw in [dict(self.low, amount_agorot=True),
                    dict(self.low, amount_agorot=-1),
                    dict(self.low, extra='x'),
                    dict(self.low, currency='USD')]:
            with self.assertRaises(ValueError):
                validate(raw)
        self.assertEqual(self.count(), 0)

    def test_policy(self):
        self.assertEqual(decide(validate(self.low)), 'ALLOW')
        self.assertEqual(decide(validate(self.high)), 'APPROVAL_REQUIRED')
        self.assertEqual(decide(validate(mock_propose('R4','C4','O4',50000))), 'ALLOW')
        for raw in [dict(self.low, customer_id='wrong'),
                    dict(self.low, amount_agorot=100),
                    mock_propose('R3','C3','O3',9000),
                    mock_propose('R5','C5','O5',85000)]:
            self.assertEqual(decide(validate(raw)), 'DENY')

    def test_hash(self):
        self.assertEqual(action_hash(validate(self.low)),
                         action_hash(validate(dict(reversed(list(self.low.items()))))))
        self.assertNotEqual(action_hash(validate(self.low)),
                            action_hash(validate(dict(self.low, amount_agorot=1))))

    def test_low_duplicate(self):
        self.assertEqual(run(self.db, self.low, 100), 'SUCCEEDED')
        self.assertEqual(run(self.db, self.low, 101), 'SUCCEEDED')
        self.assertEqual(self.count(), 1)
        self.assertEqual(run(self.db, dict(self.low, request_id='R9'), 102), 'REJECTED')
        self.assertEqual(self.count(), 1)
        with self.assertRaises(ValueError):
            run(self.db, dict(self.low, amount_agorot=1), 103)
        self.assertEqual(self.count(), 1)

    def test_high_expiry_and_binding(self):
        self.assertEqual(run(self.db, self.high, 100), 'AWAITING_APPROVAL')
        req = validate(self.high)
        with self.assertRaises(Denied):
            execute(self.db, req, None, 100)
        with self.assertRaises(ValueError):
            grant(self.db, req, 'BAD', 'not-manager', 100)
        grant(self.db, req, 'A1', 'manager-demo', 100)
        other = validate(dict(self.high, request_id='R99'))
        with self.assertRaises(Denied):
            execute(self.db, other, 'A1', 101)
        with self.assertRaises(Denied):
            execute(self.db, req, 'A1', 280)
        self.assertEqual(self.count(), 0)
        self.assertEqual(run(self.db, self.high, 279, 'A1'), 'SUCCEEDED')

    def test_unknown(self):
        self.assertEqual(run(self.db, self.low, 100, lose_reply=True), 'UNKNOWN')
        self.assertEqual(self.count(), 1)
        self.assertEqual(run(self.db, self.low, 101), 'UNKNOWN')
        self.assertEqual(reconcile(self.db, self.low, 102), 'SUCCEEDED')
        self.assertEqual(self.count(), 1)
        n = self.db.execute("SELECT COUNT(*) FROM events WHERE event_type='refund_committed'").fetchone()[0]
        self.assertEqual(n, 1)

    def test_simulation(self):
        self.assertEqual(simulate(12,8,1,True), dict(p95=9,max_wait=0,violations=0))
        self.assertEqual(simulate(12,2,1,True), dict(p95=53,max_wait=44,violations=11))
        self.assertEqual(simulate(12,2,3,True), dict(p95=9,max_wait=0,violations=0))
        self.assertEqual(simulate(12,2,1,False), dict(p95=3,max_wait=0,violations=0))

if __name__ == '__main__':
    unittest.main()
