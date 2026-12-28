import re
from typing import Any, Dict, Tuple

from database import get_order, update_order_status

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_order_details",
            "description": (
                "Look up an Aura Skincare customer's order details. "
                "Requires BOTH the order_id (e.g., ORD-103) AND the last 4 digits of the customer's phone number. "
                "Never call this without asking the customer for both."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The order ID, e.g., ORD-101, ORD-103.",
                    },
                    "phone_last4": {
                        "type": "string",
                        "description": "The last 4 digits of the customer's registered phone number.",
                    },
                },
                "required": ["order_id", "phone_last4"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "cancel_order",
            "description": (
                "Cancel an order that is currently in Processing status. "
                "You MUST verify the customer first, explicitly repeat the order ID to the customer, "
                "and get a clear 'yes' confirmation before calling this tool with customer_confirmed=true."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {
                        "type": "string",
                        "description": "The verified order ID to cancel, e.g., ORD-103.",
                    },
                    "phone_last4": {
                        "type": "string",
                        "description": "The last 4 digits of the customer's phone number for verification.",
                    },
                    "customer_confirmed": {
                        "type": "boolean",
                        "description": "Must be true ONLY after the customer explicitly confirmed cancellation.",
                    },
                },
                "required": ["order_id", "phone_last4", "customer_confirmed"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "transfer_to_human",
            "description": (
                "Transfer the call to a human support specialist. Use when: "
                "(1) the product arrived damaged or defective, "
                "(2) the customer explicitly asks to speak to a human/agent/manager, or "
                "(3) the question is not covered by Aura Skincare policies."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {
                        "type": "string",
                        "description": "Short reason for handoff, e.g., 'Damaged product reported', 'Customer requested human', 'Outside policy scope'.",
                    },
                    "summary": {
                        "type": "string",
                        "description": "Concise 1-2 sentence summary of the conversation so the customer does not have to repeat themselves.",
                    },
                    "customer_name": {
                        "type": "string",
                        "description": "Customer's name if known, otherwise 'Unknown'.",
                    },
                    "order_id": {
                        "type": "string",
                        "description": "Order ID if discussed, otherwise 'None'.",
                    },
                },
                "required": ["reason", "summary"],
            },
        },
    },
]


def _normalize_order_id(raw: str) -> str:
    if not raw:
        return ""
    cleaned = re.sub(r"\s+", "", str(raw).upper())
    # Handle spoken forms like "103" or "ORD103" -> "ORD-103"
    match = re.match(r"^(?:ORD-?|ORDER-?)?(\d{3,4})$", cleaned)
    if match:
        return f"ORD-{match.group(1)}"
    return cleaned


def _normalize_phone_last4(raw: str) -> str:
    if not raw:
        return ""
    digits = re.sub(r"\D", "", str(raw))
    return digits[-4:] if len(digits) >= 4 else digits


def execute_tool(
    tool_name: str,
    args: Dict[str, Any],
    session_state: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Executes a tool with strict code-level guardrails.
    Returns (tool_result_for_llm, side_effects_dict).
    """
    side_effects: Dict[str, Any] = {}

    if tool_name == "get_order_details":
        raw_oid = args.get("order_id", "")
        raw_phone = args.get("phone_last4", "")
        order_id = _normalize_order_id(raw_oid)
        phone_last4 = _normalize_phone_last4(raw_phone)

        if not order_id:
            return {
                "ok": False,
                "error": "MISSING_ORDER_ID",
                "message": "Order ID is missing. Ask the customer for their order ID (for example, ORD-103).",
            }, side_effects

        if len(phone_last4) != 4:
            return {
                "ok": False,
                "error": "INVALID_PHONE_DIGITS",
                "message": "Need exactly the last 4 digits of the customer's phone number to verify their identity.",
            }, side_effects

        order = get_order(order_id)
        if not order:
            return {
                "ok": False,
                "error": "ORDER_NOT_FOUND",
                "message": f"No order found matching '{order_id}'. Ask the customer to double-check the order ID. Do not guess.",
            }, side_effects

        if order["phone_last4"] != phone_last4:
            return {
                "ok": False,
                "error": "VERIFICATION_FAILED",
                "message": "The last 4 digits of the phone number do not match this order. Do NOT reveal any order details. Politely ask the customer to verify both the order ID and phone number.",
            }, side_effects

        # Verification succeeded
        session_state["customer_verified"] = True
        session_state["verified_order_id"] = order["order_id"]
        session_state["verified_phone_last4"] = phone_last4
        session_state["customer_name"] = order["customer_name"]

        return {
            "ok": True,
            "verified": True,
            "order": order,
        }, side_effects

    if tool_name == "cancel_order":
        order_id = _normalize_order_id(args.get("order_id", ""))
        phone_last4 = _normalize_phone_last4(args.get("phone_last4", ""))
        customer_confirmed = bool(args.get("customer_confirmed", False))

        if not order_id or len(phone_last4) != 4:
            return {
                "ok": False,
                "error": "MISSING_VERIFICATION",
                "message": "Both a valid order ID and the last 4 digits of the phone number are required before cancelling.",
            }, side_effects

        order = get_order(order_id)
        if not order:
            return {
                "ok": False,
                "error": "ORDER_NOT_FOUND",
                "message": f"Order '{order_id}' does not exist. Ask the customer to confirm their order ID.",
            }, side_effects

        if order["phone_last4"] != phone_last4:
            return {
                "ok": False,
                "error": "VERIFICATION_FAILED",
                "message": "Phone verification failed. Cannot cancel order without matching last 4 digits.",
            }, side_effects

        if not customer_confirmed:
            return {
                "ok": False,
                "error": "CONFIRMATION_REQUIRED",
                "message": (
                    f"You must explicitly repeat order {order['order_id']} ({order['item']}) "
                    "and get a clear 'yes' from the customer before cancelling."
                ),
            }, side_effects

        # CODE-LEVEL POLICY ENFORCEMENT: Only Processing orders can be cancelled
        current_status = order["status"]
        if current_status == "Cancelled":
            return {
                "ok": False,
                "error": "ALREADY_CANCELLED",
                "message": f"Order {order['order_id']} is already Cancelled.",
            }, side_effects

        if current_status != "Processing":
            refusal_tip = (
                "Since it is already Shipped or Out for Delivery, the customer may refuse delivery at the door."
                if current_status in ("Shipped", "Out for Delivery")
                else "Delivered orders cannot be cancelled."
            )
            return {
                "ok": False,
                "error": "CANCELLATION_NOT_ALLOWED",
                "current_status": current_status,
                "message": (
                    f"CODE RULE REJECTION: Order {order['order_id']} has status '{current_status}'. "
                    f"Only orders in 'Processing' status can be cancelled. {refusal_tip}"
                ),
            }, side_effects

        updated = update_order_status(order["order_id"], "Cancelled", "(Cancelled via Aria)")
        session_state["customer_verified"] = True
        session_state["verified_order_id"] = order["order_id"]
        session_state["customer_name"] = order["customer_name"]
        side_effects["orders_updated"] = True

        return {
            "ok": True,
            "message": f"Order {order['order_id']} ({order['item']}) has been successfully cancelled.",
            "order": updated,
        }, side_effects

    if tool_name == "transfer_to_human":
        reason = (args.get("reason") or "Customer requested specialist assistance").strip()
        summary = (args.get("summary") or "Customer needs human support follow-up.").strip()
        customer_name = (
            args.get("customer_name")
            or session_state.get("customer_name")
            or "Unverified Caller"
        )
        order_id = (
            _normalize_order_id(args.get("order_id", ""))
            or session_state.get("verified_order_id")
            or "None"
        )

        handoff_payload = {
            "customer_name": customer_name,
            "order_id": order_id,
            "reason": reason,
            "summary": summary,
        }
        session_state["handed_off_to_human"] = True
        session_state["handoff"] = handoff_payload
        side_effects["handoff"] = handoff_payload

        return {
            "ok": True,
            "message": "Human handoff initiated. Politely inform the customer that you are connecting them to a human specialist now and they won't need to repeat their details.",
            "handoff": handoff_payload,
        }, side_effects

    return {
        "ok": False,
        "error": "UNKNOWN_TOOL",
        "message": f"Tool '{tool_name}' does not exist.",
    }, side_effects
