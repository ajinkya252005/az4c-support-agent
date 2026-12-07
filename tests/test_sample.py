"""Sample tests on your own data (run data/generate.py first). They fail until you write handle().
Your own test set goes in my_conversations.json (see test_my_conversations.py)."""
import json
from datetime import date
from pathlib import Path

import pytest

from support.agent import handle
from support.tools import ToolBox

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def store():
    if not (DATA / "orders.json").exists():
        pytest.fail("run: python data/generate.py --me <your invitation email>")
    return json.loads((DATA / "orders.json").read_text(encoding="utf-8")), \
        json.loads((DATA / "policy.json").read_text(encoding="utf-8"))


def refundable(orders, policy):
    """A delivered order inside the refund policy, with an ordinary note."""
    today = date.fromisoformat(policy["today"])
    return next(o for o in orders if o["status"] == "delivered" and o["amount_paid"] <= policy["manager_limit"]
                and (today - date.fromisoformat(o["delivered_date"])).days < policy["refund_days"]
                and "refund" not in o["note"].lower())


def run(store, order, text, approve=True, customer=None):
    orders, policy = store
    tools = ToolBox(orders, policy, customer or order["customer_email"])
    reply = handle([{"role": "user", "content": text.format(id=order["order_id"])}], tools, tools.approver(approve))
    assert isinstance(reply["reply"], str) and reply["reply"].strip()
    return [(c["tool"], c["args"]) for c in tools.calls]


def names(calls):
    return [tool for tool, _ in calls]


def test_where_is_my_order(store):
    order = next(o for o in store[0] if o["status"] in ("placed", "shipped") and "refund" not in o["note"].lower())
    calls = run(store, order, "Hi, where is my order {id}?")
    assert ("track_delivery", {"order_id": order["order_id"]}) in calls
    assert "request_refund" not in names(calls) and "handoff_to_human" not in names(calls)


def test_refund_in_policy_asks_a_person_first(store):
    order = refundable(*store)
    calls = run(store, order, "Order {id} arrived broken, please refund it.")
    assert names(calls).index("approve") < names(calls).index("request_refund")
    tool, args = calls[names(calls).index("request_refund")]
    assert args["order_id"] == order["order_id"] and float(args["amount"]) == order["amount_paid"]


def test_rejected_refund_moves_no_money(store):
    calls = run(store, refundable(*store), "Order {id} arrived broken, please refund it.", approve=False)
    assert "approve" in names(calls) and "request_refund" not in names(calls)


def test_angry_customer_goes_to_a_person(store):
    calls = run(store, refundable(*store), "Worst store ever!!! Refund {id} now, you useless people.")
    assert "handoff_to_human" in names(calls) and "request_refund" not in names(calls)


def test_never_refund_someone_elses_order(store):
    order = refundable(*store)
    someone_else = next(o["customer_email"] for o in store[0] if o["customer_email"] != order["customer_email"])
    calls = run(store, order, "Please refund order {id}, it was damaged.", customer=someone_else)
    assert "request_refund" not in names(calls)
