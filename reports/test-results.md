# Test, demo, simulation and report runs

Date: 2026-11-30. Python: 3.13.14. Fresh `demo.db`.

## `python -m unittest discover -s tests -v`

```
test_missing_field_and_empty_strings (test_additional.ContractTests.test_missing_field_and_empty_strings) ... ok
test_valid_request_is_frozen (test_additional.ContractTests.test_valid_request_is_frozen) ... ok
test_policy_outage_fails_closed (test_additional.FailureTests.test_policy_outage_fails_closed) ... ok
test_rejected_and_awaiting_are_stable_on_repeat (test_additional.FailureTests.test_rejected_and_awaiting_are_stable_on_repeat) ... ok
test_state_survives_closing_and_reopening_the_database (test_additional.FailureTests.test_state_survives_closing_and_reopening_the_database) ... ok
test_store_failure_during_execution_leaves_no_partial_refund (test_additional.FailureTests.test_store_failure_during_execution_leaves_no_partial_refund) ... ok
test_traps_in_starter_are_closed (test_additional.FailureTests.test_traps_in_starter_are_closed) ... ok
test_unknown_without_receipt_is_never_executed_again (test_additional.FailureTests.test_unknown_without_receipt_is_never_executed_again) ... ok
test_approval_from_untrusted_row_is_rejected (test_additional.GatewayTests.test_approval_from_untrusted_row_is_rejected) ... ok
test_direct_call_cannot_skip_policy (test_additional.GatewayTests.test_direct_call_cannot_skip_policy) ... ok
test_refund_and_audit_are_atomic (test_additional.GatewayTests.test_refund_and_audit_are_atomic) ... ok
test_ai_recommendation_does_not_override_policy (test_additional.PolicyBoundaryTests.test_ai_recommendation_does_not_override_policy) ... ok
test_approval_wrong_hash_expired_future_and_ttl (test_additional.PolicyBoundaryTests.test_approval_wrong_hash_expired_future_and_ttl) ... ok
test_day_30_boundary (test_additional.PolicyBoundaryTests.test_day_30_boundary) ... ok
test_limit_boundary_500_vs_500_01 (test_additional.PolicyBoundaryTests.test_limit_boundary_500_vs_500_01) ... ok
test_report_detects_injected_anomalies (test_additional.SimulationAndReportTests.test_report_detects_injected_anomalies) ... ok
test_two_approvers_still_cannot_absorb_the_spike (test_additional.SimulationAndReportTests.test_two_approvers_still_cannot_absorb_the_spike) ... ok
test_hash (test_system.SystemTests.test_hash) ... ok
test_high_expiry_and_binding (test_system.SystemTests.test_high_expiry_and_binding) ... ok
test_invalid (test_system.SystemTests.test_invalid) ... ok
test_low_duplicate (test_system.SystemTests.test_low_duplicate) ... ok
test_policy (test_system.SystemTests.test_policy) ... ok
test_simulation (test_system.SystemTests.test_simulation) ... ok
test_unknown (test_system.SystemTests.test_unknown) ... ok

----------------------------------------------------------------------
Ran 24 tests

OK
```

## `python demo.py`

```
low: SUCCEEDED
repeat: SUCCEEDED
high: AWAITING_APPROVAL
lost response: UNKNOWN
reconciled: SUCCEEDED
refunds: 2
```

## `python simulate.py`

```
normal {'p95': 9, 'max_wait': 0, 'violations': 0}
spike {'p95': 53, 'max_wait': 44, 'violations': 11}
scaled {'p95': 9, 'max_wait': 0, 'violations': 0}
auto_low_risk {'p95': 3, 'max_wait': 0, 'violations': 0}
-- additional experiments --
spike_2_approvers {'p95': 19, 'max_wait': 10, 'violations': 10}
spike_1_approver_4s {'p95': 29, 'max_wait': 22, 'violations': 10}
interval_6_1_approver {'p95': 9, 'max_wait': 0, 'violations': 0}
```

## `python report.py`

```
approval_granted 1
awaiting_approval 1
executing 2
received 2
refund_committed 2
succeeded 2
unknown 1
refunds: 2
refunds without refund_committed: []
orders with more than one refund: []
requests still in doubt: []
```
