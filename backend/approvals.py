"""Keep one-use approval separate from the model, for both web and terminal runs."""
from contextvars import ContextVar
from decimal import Decimal
import logging

# Each invocation gets its own list. Parallel conversations cannot share permission.
# LangChain copies this context when tools run in worker threads.
_approved_refunds = ContextVar("approved_refunds", default=None)


def clear_approvals() -> None:
    """Start or finish an invocation with no unused approval."""
    _approved_refunds.set([])


def consume_approval(order_id: str, amount: Decimal) -> bool:
    """Remove one approval only when both the order and amount match."""
    refunds = _approved_refunds.get() or []
    for refund in refunds:
        if refund["order_id"] == order_id and refund["amount"] == amount:
            refunds.remove(refund)
            return True
    return False


def make_decision(action: dict, choice: str) -> dict:
    """Translate a person's answer into the decision format LangChain expects."""
    if choice == "approve" and action["name"] == "issue_refund":
        return {"type": "approve"}
    return {"type": "reject", "message": "Human rejected this action. Do not retry it."}


def grant_approvals(actions: list, decisions: list) -> None:
    """Allow only the exact approved actions immediately before a run resumes."""
    clear_approvals()
    for action, decision in zip(actions, decisions):
        if decision["type"] == "approve":
            details = action["args"]
            _approved_refunds.get().append({
                "order_id": details["order_id"],
                "amount": Decimal(str(details["amount"])),
            })


def review_actions(actions: list) -> dict:
    """Ask in the terminal; the web app supplies the same decisions with buttons."""
    decisions = []
    for action in actions:
        print("Pending approval:", action["name"], action["args"])
        choice = input("approve / reject: ").strip().lower()
        decisions.append(make_decision(action, choice))
        logging.info("APPROVAL | %s", decisions[-1]["type"])
    return {"decisions": decisions}
