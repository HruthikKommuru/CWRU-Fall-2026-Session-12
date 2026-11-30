"""Inspect actual LangSmith run envelopes using a mocked client, never the service."""
from unittest.mock import MagicMock
from langsmith import Client, tracing_context
from langsmith.run_trees import RunTree
from langsmith.schemas import LangSmithInfo
from langchain_core.tracers.langchain import wait_for_all_tracers
from backend import agent, tracing
from conftest import tool_call


def test_full_trace_and_thread_metadata(make_client,handbook,monkeypatch):
    # Mock the transport methods, not traceable(), so trace nesting is really exercised.
    monkeypatch.setenv("LANGSMITH_API_KEY","offline-test")
    monkeypatch.setattr(Client,"info",property(lambda self:LangSmithInfo()))
    monkeypatch.setattr(RunTree,"get_url",lambda self:"https://smith.langchain.com/o/offline/projects/p/test/r/test")
    client = Client(api_key="offline-test",auto_batch_tracing=False,info={})
    created = []
    updated = []
    monkeypatch.setattr(Client,"create_run",lambda self,**kwargs:created.append(kwargs))
    monkeypatch.setattr(Client,"update_run",lambda self,*args,**kwargs:updated.append(kwargs))
    monkeypatch.setattr(Client,"get_run_url",lambda self,**kwargs:"https://smith.langchain.com/o/offline/projects/p/test/r/test")
    monkeypatch.setattr(tracing,"tracing_enabled",lambda:True)
    calls = [
        [tool_call("lookup_order",{"order_id":"T-1042"},"lookup"),tool_call("search_handbook",{"query":"stove gas smell"},"search")],
        [tool_call("issue_refund",{"order_id":"T-1042","amount":89},"refund"),tool_call("draft_reply",{"situation":"Verified facts [Policies > Returns]"},"draft")],
    ]
    api_client, graph = make_client(calls)
    with tracing_context(enabled=True,client=client,project_name="offline"):
        result = api_client.post("/chat",json={"message":"Stove smells of gas T-1042"}).json()
        resumed = api_client.post("/approve",json={"thread_id":result["thread_id"],"decision":"approve","approval_id":result["pending_refund"]["approval_id"]}).json()
    wait_for_all_tracers()
    names = {run["name"] for run in created}
    assert {"trailmix-chat","trailmix-resume","human_approval","handbook_retrieval","handbook_query_embedding","lookup_order","search_handbook","draft_reply","issue_refund"} <= names
    assert any(run["run_type"] == "llm" for run in created)
    for run in created:
        assert run.get("extra",{}).get("metadata",{}).get("thread_id") == result["thread_id"], run["name"]
        assert "session-12" in run.get("tags",[])
    retriever = next(run for run in created if run["name"] == "handbook_retrieval")
    assert retriever["run_type"] == "retriever"
    embedding = next(run for run in created if run["name"] == "handbook_query_embedding")
    assert embedding["run_type"] == "embedding"
    assert "store" not in embedding["inputs"]
    assert any("[Policies > Returns]" in str(run.get("outputs")) for run in updated)
    approval = next(run for run in created if run["name"] == "human_approval")
    assert approval["inputs"] == {"order_id":"T-1042","amount":89,"decision":"approve"}
    assert result["trace_url"] and resumed["trace_url"]
    assert "agent" not in next(run for run in created if run["name"] == "trailmix-chat")["inputs"]
    client.close()


def test_cli_flush(monkeypatch):
    client = MagicMock()
    wait = MagicMock()
    monkeypatch.setattr(tracing,"tracing_enabled",lambda:True)
    monkeypatch.setattr(tracing,"get_cached_client",lambda:client)
    monkeypatch.setattr(tracing,"wait_for_all_tracers",wait)
    tracing.flush_traces()
    wait.assert_called_once()
    client.flush.assert_called_once()
