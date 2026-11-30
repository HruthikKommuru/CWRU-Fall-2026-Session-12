"""Small LangSmith helpers. Tracing is optional and never needed by offline tests."""
import logging
import os
from langsmith import get_current_run_tree, traceable, tracing_context
from langsmith.run_trees import get_cached_client
from langchain_core.tracers.langchain import wait_for_all_tracers


def tracing_enabled() -> bool:
    """Require an explicit switch and a private key before sending traces."""
    return os.getenv("LANGSMITH_TRACING", "false").lower() == "true" and bool(os.getenv("LANGSMITH_API_KEY"))


def conversation_trace(thread_id: str, channel: str):
    """Give the parent trace and its children the same conversation metadata."""
    return tracing_context(
        enabled=tracing_enabled(),
        project_name=os.getenv("LANGSMITH_PROJECT", "trailmix-session-12"),
        metadata={"thread_id": thread_id},
        tags=["session-12", channel],
    )


def current_trace_url():
    """Return a private LangSmith trace link when available; never create a public link."""
    if not tracing_enabled():
        return None
    try:
        run = get_current_run_tree()
        if run:
            return run.get_url()
    except Exception:
        logging.warning("Trace link unavailable; check your LangSmith project.")
    return None


@traceable(name="human_approval")
def record_approval(order_id: str, amount: float, decision: str) -> dict:
    """Make the human's exact decision visible as a separate trace step."""
    return {"order_id": order_id, "amount": amount, "decision": decision}


def flush_traces() -> None:
    """Wait for queued traces before the CLI or web server exits."""
    if tracing_enabled():
        try:
            wait_for_all_tracers()
            get_cached_client().flush()
        except Exception:
            logging.warning("Could not flush traces; check LangSmith connectivity.")
