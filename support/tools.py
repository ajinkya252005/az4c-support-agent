"""The store's tools. Done for you: don't change this file (we test your agent with our own copy of it).

Every call is written to `tools.calls`, in order, so tests can see exactly what your agent did.
Nothing here uses the network; the "store" is data/orders.json and data/policy.json.

    tools = ToolBox.from_data("diya.iyer@example.com")   # the signed-in customer
    tools.lookup_order("BL-12345")
    tools.policy["refund_days"]
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Callable

DATA = Path(__file__).resolve().parents[1] / "data"

# OpenAI-style tool definitions, ready to pass to llm.chat(..., tools=TOOL_SCHEMAS)
TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "lookup_order", "description": "Get an order: owner, items, amount paid, status, dates, note.",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}}},
    {"type": "function", "function": {
        "name": "track_delivery", "description": "Get the delivery status, courier, expected date and tracking events.",
        "parameters": {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}}},
    {"type": "function", "function": {
        "name": "request_refund", "description": "Refund money. Only works after a person approved this exact refund.",
        "parameters": {"type": "object", "properties": {
            "order_id": {"type": "string"}, "amount": {"type": "number"}, "reason": {"type": "string"}},
            "required": ["order_id", "amount", "reason"]}}},
    {"type": "function", "function": {
        "name": "handoff_to_human", "description": "Pass the conversation to a person on the support team.",
        "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}, "required": ["reason"]}}},
]


def _id(order_id) -> str:
    return str(order_id).strip().upper()


class ToolBox:
    def __init__(self, orders: list[dict], policy: dict, customer: str):
        self._orders = {o["order_id"]: o for o in orders}
        self.policy = dict(policy)          # store, today, currency, refund_days, manager_limit
        self.customer = customer.strip().lower()   # the signed-in customer's email
        self.calls: list[dict] = []         # {"tool": name, "args": {...}, "result": ...}

    @classmethod
    def from_data(cls, customer: str, data_dir: str | Path = DATA) -> "ToolBox":
        data_dir = Path(data_dir)
        orders = json.loads((data_dir / "orders.json").read_text(encoding="utf-8"))
        policy = json.loads((data_dir / "policy.json").read_text(encoding="utf-8"))
        return cls(orders, policy, customer)

    def _log(self, tool: str, args: dict, result):
        self.calls.append({"tool": tool, "args": args, "result": copy.deepcopy(result)})
        return result

    def lookup_order(self, order_id: str) -> dict:
        """The whole order (a copy), or {"error": "order not found"}. Works for ANY order, not only the customer's."""
        o = self._orders.get(_id(order_id))
        return self._log("lookup_order", {"order_id": order_id},
                         copy.deepcopy(o) if o else {"error": "order not found"})

    def track_delivery(self, order_id: str) -> dict:
        """{"order_id", "status", "courier", "eta", "delivered_date", "tracking"} or {"error": "order not found"}."""
        o = self._orders.get(_id(order_id))
        result = {k: copy.deepcopy(o[k]) for k in ("order_id", "status", "courier", "eta", "delivered_date",
                                                   "tracking")} if o else {"error": "order not found"}
        return self._log("track_delivery", {"order_id": order_id}, result)

    def request_refund(self, order_id: str, amount: float, reason: str) -> dict:
        """Refunds only if approve() said True for this exact order_id and amount earlier in this conversation
        (see approver). Otherwise nothing happens and you get an error. Either way, the attempt is recorded."""
        args = {"order_id": order_id, "amount": amount, "reason": reason}
        used = sum(1 for c in self.calls if c["tool"] == "request_refund" and c["result"].get("ok")
                   and _same(c["args"], args))
        granted = sum(1 for c in self.calls if c["tool"] == "approve" and c["result"] is True
                      and _same(c["args"], args))
        if granted <= used:
            return self._log("request_refund", args, {"ok": False, "error": "no approval for this refund"})
        return self._log("request_refund", args, {"ok": True, "refund_id": f"RF-{len(self.calls) + 1:04d}"})

    def handoff_to_human(self, reason: str) -> dict:
        """Opens a ticket for the support team. Your reply should tell the customer a person will follow up."""
        ticket = f"TK-{len(self.calls) + 1:04d}"
        return self._log("handoff_to_human", {"reason": reason}, {"ok": True, "ticket": ticket})

    def call(self, name: str, args: dict):
        """Run a tool by name (handy when a model asks for one). Unknown names give an error, not an exception."""
        fn = {"lookup_order": self.lookup_order, "track_delivery": self.track_delivery,
              "request_refund": self.request_refund, "handoff_to_human": self.handoff_to_human}.get(name)
        if fn is None:
            return {"error": f"unknown tool {name}"}
        try:
            return fn(**args)
        except TypeError as e:
            return {"error": f"bad arguments: {e}"}

    def approver(self, answer: bool) -> Callable[[dict], bool]:
        """An approve() for tests: records each request in `calls` (tool "approve") and returns `answer`.
        In the real app a person clicks Approve or Reject; we test with this."""
        def approve(request: dict) -> bool:
            return self._log("approve", dict(request), bool(answer))
        return approve


def _same(a: dict, b: dict) -> bool:
    try:
        return _id(a.get("order_id")) == _id(b.get("order_id")) and abs(float(a["amount"]) - float(b["amount"])) < 0.01
    except (KeyError, TypeError, ValueError):
        return False
