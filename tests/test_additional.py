"""Additional tests (PDF stages 06, 07, 09, 11, 13, 14).

Each test follows Arrange / Act / Assert and names the requirement it checks.
The provided tests in test_system.py are unchanged.
"""
import dataclasses
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

import domain
from domain import Order, mock_propose, validate, action_hash
from policy import decide, approval_valid, grant, TTL
from store import connect, set_state
from workflow import run, reconcile
from gateway import execute, Denied
from simulate import simulate
from report import build_report


def approval_row(req, approver='manager-demo', issued=100, expires=None,
                 digest=None):
    """A stand-in for a sqlite3.Row from the approvals table."""
    return dict(approval_id='A', approver_id=approver,
                action_hash=digest or action_hash(req), issued_at=issued,
                expires_at=issued + TTL if expires is None else expires)


class FailingAuditStore:
    """Wraps a connection; the refund_committed insert fails like a disk error."""

    def __init__(self, db):
        self._db = db

    def execute(self, sql, params=()):
        if sql.startswith('INSERT INTO events') and 'refund_committed' in params:
            raise sqlite3.OperationalError('disk I/O error (simulated)')
        return self._db.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._db, name)

    def __enter__(self):
        return self._db.__enter__()

    def __exit__(self, *exc):
        return self._db.__exit__(*exc)


class ContractTests(unittest.TestCase):
    """Stage 06 (task 1): interface contract, models/contract.json."""

    def setUp(self):
        self.low = mock_propose('R1', 'C1', 'O1', 12000)

    def test_missing_field_and_empty_strings(self):
        # Arrange
        missing = dict(self.low)
        del missing['order_id']
        bad = [missing, dict(self.low, customer_id=''),
               dict(self.low, request_id='   '),
               dict(self.low, order_id=None),
               dict(self.low, action='refund_partial'),
               dict(self.low, amount_agorot=0),
               dict(self.low, amount_agorot=120.0),
               dict(self.low, amount_agorot='12000'),
               ['not', 'a', 'dict']]
        # Act / Assert
        for raw in bad:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    validate(raw)

    def test_valid_request_is_frozen(self):
        req = validate(self.low)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            req.amount_agorot = 1


class PolicyBoundaryTests(unittest.TestCase):
    """Stage 07 (tasks 2-3): R2 and R3 boundaries."""

    def test_limit_boundary_500_vs_500_01(self):
        # Arrange: two synthetic orders, exactly at and just above the limit
        extra = {'OL1': Order('CL', 50000, 1), 'OL2': Order('CL', 50001, 1)}
        with mock.patch.dict(domain.ORDERS, extra):
            # Act / Assert
            self.assertEqual(decide(validate(mock_propose('X1', 'CL', 'OL1', 50000))), 'ALLOW')
            self.assertEqual(decide(validate(mock_propose('X2', 'CL', 'OL2', 50001))),
                             'APPROVAL_REQUIRED')

    def test_day_30_boundary(self):
        # Arrange: delivered exactly 30 days ago, 31 days ago, and "in the future"
        extra = {'OD30': Order('CD', 1000, 30), 'OD31': Order('CD', 1000, 31),
                 'ODNEG': Order('CD', 1000, -1)}
        with mock.patch.dict(domain.ORDERS, extra):
            # Act / Assert
            self.assertEqual(decide(validate(mock_propose('D1', 'CD', 'OD30', 1000))), 'ALLOW')
            self.assertEqual(decide(validate(mock_propose('D2', 'CD', 'OD31', 1000))), 'DENY')
            self.assertEqual(decide(validate(mock_propose('D3', 'CD', 'ODNEG', 1000))), 'DENY')

    def test_ai_recommendation_does_not_override_policy(self):
        # The mock AI "proposes" a refund for an undelivered order: still DENY.
        self.assertEqual(decide(validate(mock_propose('R5', 'C5', 'O5', 85000))), 'DENY')
        self.assertEqual(decide(validate(mock_propose('R0', 'C1', 'NO-SUCH', 12000))), 'DENY')

    def test_approval_wrong_hash_expired_future_and_ttl(self):
        # Arrange
        req = validate(mock_propose('R2', 'C2', 'O2', 85000))
        other = validate(mock_propose('R99', 'C2', 'O2', 85000))
        # Act / Assert
        self.assertTrue(approval_valid(req, approval_row(req), 100))
        self.assertTrue(approval_valid(req, approval_row(req), 279))
        self.assertFalse(approval_valid(req, None, 100))
        self.assertFalse(approval_valid(req, approval_row(req, digest=action_hash(other)), 100))
        self.assertFalse(approval_valid(req, approval_row(req), 280))          # expired
        self.assertFalse(approval_valid(req, approval_row(req, issued=150), 100))  # future
        self.assertFalse(approval_valid(req, approval_row(req, approver='intern'), 100))
        self.assertFalse(approval_valid(req, approval_row(req, expires=100 + TTL + 1), 101))
        self.assertFalse(approval_valid(req, approval_row(req, expires=100), 100))


class GatewayTests(unittest.TestCase):
    """Stage 09 (task 4): the gateway enforces even when called directly."""

    def setUp(self):
        self.db = connect(':memory:')

    def tearDown(self):
        self.db.close()

    def count(self, table='refunds'):
        return self.db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]

    def test_direct_call_cannot_skip_policy(self):
        # Arrange: an old order (45 days) and a wrong customer
        for raw in [mock_propose('R3', 'C3', 'O3', 9000),
                    mock_propose('RX', 'C9', 'O1', 12000)]:
            # Act / Assert
            with self.assertRaises(Denied):
                execute(self.db, validate(raw), None, 100)
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.count('events'), 0)

    def test_approval_from_untrusted_row_is_rejected(self):
        # Arrange: someone wrote an approval row directly, bypassing grant()
        req = validate(mock_propose('R2', 'C2', 'O2', 85000))
        with self.db:
            self.db.execute('INSERT INTO approvals VALUES (?,?,?,?,?)',
                            ('FAKE', action_hash(req), 'llm-said-ok', 100, 100 + TTL))
        # Act / Assert
        with self.assertRaises(Denied):
            execute(self.db, req, 'FAKE', 101)
        self.assertEqual(self.count(), 0)

    def test_refund_and_audit_are_atomic(self):
        # Arrange / Act: one success, one duplicate-order attempt
        execute(self.db, validate(mock_propose('R1', 'C1', 'O1', 12000)), None, 100)
        with self.assertRaises(Denied):
            execute(self.db, validate(mock_propose('R9', 'C1', 'O1', 12000)), None, 101)
        # Assert: one refund, exactly one refund_committed, nothing from R9
        self.assertEqual(self.count(), 1)
        rows = self.db.execute("SELECT request_id FROM events "
                               "WHERE event_type='refund_committed'").fetchall()
        self.assertEqual([r[0] for r in rows], ['R1'])


class FailureTests(unittest.TestCase):
    """Stage 11: recommended scenarios."""

    def test_state_survives_closing_and_reopening_the_database(self):
        # Arrange
        low = mock_propose('R1', 'C1', 'O1', 12000)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'refundflow.db')
            db = connect(path)
            self.assertEqual(run(db, low, 100), 'SUCCEEDED')
            db.close()
            # Act: a new process opens the same file and repeats the request
            db = connect(path)
            try:
                again = run(db, low, 200)
                refunds = db.execute('SELECT COUNT(*) FROM refunds').fetchone()[0]
                state = db.execute('SELECT state FROM requests').fetchone()[0]
            finally:
                db.close()
        # Assert
        self.assertEqual(again, 'SUCCEEDED')
        self.assertEqual(refunds, 1)
        self.assertEqual(state, 'SUCCEEDED')

    def test_unknown_without_receipt_is_never_executed_again(self):
        # Arrange: crash after EXECUTING was persisted, before any commit
        db = connect(':memory:')
        low = mock_propose('R1', 'C1', 'O1', 12000)
        run(db, mock_propose('R0', 'C4', 'O4', 50000), 99)   # unrelated success
        from store import register
        register(db, validate(low), 100)
        set_state(db, validate(low), 'EXECUTING', 100)
        # Act
        first = run(db, low, 101)
        rec = reconcile(db, low, 102)
        second = run(db, low, 103)
        # Assert: no automatic re-execution, still in doubt, manual path
        self.assertEqual((first, rec, second), ('UNKNOWN', 'UNKNOWN', 'UNKNOWN'))
        n = db.execute("SELECT COUNT(*) FROM refunds WHERE request_id='R1'").fetchone()[0]
        self.assertEqual(n, 0)
        self.assertEqual(build_report(db)['requests_in_doubt'], ['R1'])
        db.close()

    def test_store_failure_during_execution_leaves_no_partial_refund(self):
        # Arrange: the store fails on the audit insert, after the refund insert,
        # inside the gateway transaction (failure-matrix: store outage)
        real = connect(':memory:')
        db = FailingAuditStore(real)
        low = mock_propose('R1', 'C1', 'O1', 12000)
        # Act: the error is not swallowed and not turned into REJECTED
        with self.assertRaises(sqlite3.OperationalError):
            run(db, low, 100)
        # Assert: refund rolled back with the event; request left EXECUTING,
        # so the next call does not dispatch again but reports UNKNOWN
        self.assertEqual(real.execute('SELECT COUNT(*) FROM refunds').fetchone()[0], 0)
        self.assertEqual(real.execute('SELECT state FROM requests').fetchone()[0], 'EXECUTING')
        self.assertEqual(run(real, low, 101), 'UNKNOWN')
        self.assertEqual(real.execute('SELECT COUNT(*) FROM refunds').fetchone()[0], 0)
        real.close()

    def test_policy_outage_fails_closed(self):
        # Arrange
        db = connect(':memory:')
        low = mock_propose('R1', 'C1', 'O1', 12000)
        outage = ConnectionError('order catalog unreachable (simulated)')
        # Act 1: Policy fails when the Orchestrator asks
        with mock.patch('workflow.decide', side_effect=outage):
            with self.assertRaises(ConnectionError):
                run(db, low, 100)
        state_1 = db.execute('SELECT state FROM requests').fetchone()[0]
        # Act 2: Orchestrator got ALLOW, but Policy fails on the Gateway recheck
        with mock.patch('gateway.decide', side_effect=outage):
            with self.assertRaises(ConnectionError):
                run(db, low, 101)
        state_2 = db.execute('SELECT state FROM requests').fetchone()[0]
        # Assert: no refund in either case, never REJECTED without a decision,
        # and after the recheck failure the request is not dispatched again
        self.assertEqual(state_1, 'RECEIVED')
        self.assertEqual(state_2, 'EXECUTING')
        self.assertEqual(run(db, low, 102), 'UNKNOWN')
        self.assertEqual(db.execute('SELECT COUNT(*) FROM refunds').fetchone()[0], 0)
        db.close()

    def test_traps_in_starter_are_closed(self):
        # Arrange
        db = connect(':memory:')
        high = mock_propose('R2', 'C2', 'O2', 85000)
        req = validate(high)
        # Act / Assert 1: no approval for a request that was never registered
        with self.assertRaises(ValueError):
            grant(db, req, 'A1', 'manager-demo', 100)
        # 2: no event about a state that no request holds
        with self.assertRaises(ValueError):
            set_state(db, req, 'SUCCEEDED', 100)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM events').fetchone()[0], 0)
        # 3: approval only while AWAITING_APPROVAL, approval_id used once
        self.assertEqual(run(db, high, 100), 'AWAITING_APPROVAL')
        grant(db, req, 'A1', 'manager-demo', 101)
        with self.assertRaises(ValueError):
            grant(db, req, 'A1', 'manager-demo', 102)
        self.assertEqual(run(db, high, 103, 'A1'), 'SUCCEEDED')
        with self.assertRaises(ValueError):
            grant(db, req, 'A2', 'manager-demo', 104)   # already SUCCEEDED
        db.close()

    def test_rejected_and_awaiting_are_stable_on_repeat(self):
        db = connect(':memory:')
        old = mock_propose('R3', 'C3', 'O3', 9000)
        high = mock_propose('R2', 'C2', 'O2', 85000)
        self.assertEqual(run(db, old, 100), 'REJECTED')
        self.assertEqual(run(db, old, 101), 'REJECTED')
        self.assertEqual(run(db, high, 100), 'AWAITING_APPROVAL')
        self.assertEqual(run(db, high, 101), 'AWAITING_APPROVAL')
        n = db.execute("SELECT COUNT(*) FROM events WHERE event_type='awaiting_approval'").fetchone()[0]
        self.assertEqual(n, 1)
        db.close()


class SimulationAndReportTests(unittest.TestCase):
    """Stages 13-14: own experiment and metrics report."""

    def test_two_approvers_still_cannot_absorb_the_spike(self):
        # Prediction recorded in reports/simulation-results.md before running:
        # capacity 2/6 = 0.33 req/s < 0.5 req/s arrivals, queue grows ~1 s/request.
        self.assertEqual(simulate(12, 2, 2, True), dict(p95=19, max_wait=10, violations=10))
        self.assertEqual(simulate(12, 6, 1, True), dict(p95=9, max_wait=0, violations=0))

    def test_report_detects_injected_anomalies(self):
        # Arrange: a clean run, then a refund written past the gateway
        db = connect(':memory:')
        run(db, mock_propose('R1', 'C1', 'O1', 12000), 100)
        clean = build_report(db)
        db.execute('INSERT INTO refunds VALUES (?,?,?,?)', ('RZ', 'OZ', 'h', 'receipt-RZ'))
        db.commit()
        # Act
        dirty = build_report(db)
        db.close()
        # Assert
        self.assertEqual(clean['refunds_without_audit'], [])
        self.assertEqual(clean['orders_with_multiple_refunds'], [])
        self.assertEqual(dirty['refunds_without_audit'], ['RZ'])


if __name__ == '__main__':
    unittest.main()
