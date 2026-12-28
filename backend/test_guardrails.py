import os
import sys
import tempfile

# Use an isolated temporary database for tests
tmp_db = os.path.join(tempfile.gettempdir(), "aura_test_guardrails.db")
if os.path.exists(tmp_db):
    os.remove(tmp_db)
os.environ["DATABASE_PATH"] = tmp_db

sys.path.insert(0, os.path.dirname(__file__))

from database import get_order, init_db, list_orders, reset_demo_orders
from tools import execute_tool


def run_tests():
    init_db()
    assert len(list_orders()) == 6, "Expected 6 seeded orders"

    state = {}

    # 1. Wrong phone digits must NOT reveal order details
    res, _ = execute_tool("get_order_details", {"order_id": "ORD-103", "phone_last4": "9999"}, state)
    assert res["ok"] is False and res["error"] == "VERIFICATION_FAILED"
    assert "order" not in res

    # 2. Missing / bad order ID must fail gracefully
    res, _ = execute_tool("get_order_details", {"order_id": "ORD-999", "phone_last4": "1177"}, state)
    assert res["ok"] is False and res["error"] == "ORDER_NOT_FOUND"

    # 3. Valid verification returns order details
    res, _ = execute_tool("get_order_details", {"order_id": "103", "phone_last4": "1177"}, state)
    assert res["ok"] is True and res["order"]["order_id"] == "ORD-103"
    assert state["customer_verified"] is True

    # 4. Cancel without explicit customer confirmation must be refused in code
    res, _ = execute_tool(
        "cancel_order",
        {"order_id": "ORD-103", "phone_last4": "1177", "customer_confirmed": False},
        state,
    )
    assert res["ok"] is False and res["error"] == "CONFIRMATION_REQUIRED"

    # 5. Cancel on Shipped order (ORD-105) must be refused in code
    res, _ = execute_tool(
        "cancel_order",
        {"order_id": "ORD-105", "phone_last4": "7345", "customer_confirmed": True},
        state,
    )
    assert res["ok"] is False and res["error"] == "CANCELLATION_NOT_ALLOWED"
    assert get_order("ORD-105")["status"] == "Shipped"

    # 6. Cancel on Processing order (ORD-103) with confirmation must succeed and persist
    res, fx = execute_tool(
        "cancel_order",
        {"order_id": "ORD-103", "phone_last4": "1177", "customer_confirmed": True},
        state,
    )
    assert res["ok"] is True and fx.get("orders_updated") is True
    assert get_order("ORD-103")["status"] == "Cancelled"

    # 7. Reset demo data restores ORD-103 back to Processing
    reset_demo_orders()
    assert get_order("ORD-103")["status"] == "Processing"

    # 8. Human handoff records summary payload
    res, fx = execute_tool(
        "transfer_to_human",
        {"reason": "Damaged glass bottle", "summary": "ORD-106 Rose Toner arrived cracked."},
        state,
    )
    assert res["ok"] is True and state["handed_off_to_human"] is True
    assert fx["handoff"]["reason"] == "Damaged glass bottle"

    print("ALL GUARDRAIL & TOOL TESTS PASSED (8/8)")


if __name__ == "__main__":
    run_tests()
    if os.path.exists(tmp_db):
        os.remove(tmp_db)
