"""Capacity and latency model of the refund path.

Not a run of workflow.py and not a formal model of the whole system.
Learning assumptions, not measurements: fixed arrivals, 2 s initial
processing, 6 s of a human approver when approval is needed, 1 s execution,
unlimited capacity everywhere except the approval step. It does not check
approval validity or AI errors. See reports/simulation-results.md.
"""
import heapq
import math

PROCESS_S = 2
APPROVE_S = 6
EXECUTE_S = 1
TARGET_P95_S = 10


def simulate(n=12, interval=2, approvers=1, approval=True,
             approve_s=APPROVE_S):
    available = [0.0] * approvers          # time each approver becomes free
    heapq.heapify(available)
    latencies, waits = [], []
    for i in range(n):
        arrival = i * interval
        ready = arrival + PROCESS_S
        if approval:
            free = heapq.heappop(available)   # earliest free approver
            start = max(ready, free)
            finish = start + approve_s
            heapq.heappush(available, finish)
            wait = start - ready              # queueing, not service time
        else:
            finish = ready
            wait = 0
        waits.append(wait)
        latencies.append(finish + EXECUTE_S - arrival)
    ordered = sorted(latencies)
    # nearest-rank P95: with 12 samples this is the 12th value after sorting
    return dict(p95=ordered[math.ceil(.95*n)-1],
                max_wait=max(waits),
                violations=sum(x > TARGET_P95_S for x in latencies))


SCENARIOS = [
    ('normal', 8, 1, True), ('spike', 2, 1, True),
    ('scaled', 2, 3, True), ('auto_low_risk', 2, 1, False),
]

EXPERIMENTS = [
    # own experiment (PDF stage 13): predicted before running,
    # see reports/simulation-results.md
    ('spike_2_approvers', 2, 2, True, APPROVE_S),
    ('spike_1_approver_4s', 2, 1, True, 4),
    ('interval_6_1_approver', 6, 1, True, APPROVE_S),
]

if __name__ == '__main__':
    for name, interval, workers, approval in SCENARIOS:
        print(name, simulate(12, interval, workers, approval))
    print('-- additional experiments --')
    for name, interval, workers, approval, approve_s in EXPERIMENTS:
        print(name, simulate(12, interval, workers, approval, approve_s))
