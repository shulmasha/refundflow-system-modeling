from dataclasses import dataclass, asdict
from hashlib import sha256
import json

@dataclass(frozen=True)
class Request:
    request_id: str
    customer_id: str
    order_id: str
    amount_agorot: int
    currency: str
    action: str

@dataclass(frozen=True)
class Order:
    customer_id: str
    amount_agorot: int
    delivered_days_ago: int
    delivered: bool = True

ORDERS = {
    'O1': Order('C1', 12000, 5),
    'O2': Order('C2', 85000, 10),
    'O3': Order('C3', 9000, 45),
    'O4': Order('C4', 50000, 3),
    'O5': Order('C5', 85000, 1, False),
}

def mock_propose(request_id, customer_id, order_id, amount):
    return dict(request_id=request_id, customer_id=customer_id,
                order_id=order_id, amount_agorot=amount,
                currency='ILS', action='refund')

STRING_FIELDS = ('request_id', 'customer_id', 'order_id', 'currency', 'action')


def validate(raw):
    """Interface contract (models/contract.json) for the mock AI proposal.

    Structural check only: a valid Request is not yet a permitted refund.
    Eligibility is decided later by Policy against the order catalog.
    """
    expected = set(Request.__dataclass_fields__)
    if not isinstance(raw, dict) or set(raw) != expected:
        raise ValueError('invalid fields')
    for name in STRING_FIELDS:
        value = raw[name]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'invalid {name}')
    amount = raw['amount_agorot']
    # bool is a subclass of int in Python, so isinstance() is not enough.
    if type(amount) is not int or amount <= 0:
        raise ValueError('invalid amount_agorot')
    if raw['currency'] != 'ILS':
        raise ValueError('invalid currency')
    if raw['action'] != 'refund':
        raise ValueError('invalid action')
    return Request(**raw)

def action_hash(req):
    body = json.dumps(asdict(req), sort_keys=True,
                      separators=(',', ':'), ensure_ascii=True)
    return sha256(body.encode('utf-8')).hexdigest()
