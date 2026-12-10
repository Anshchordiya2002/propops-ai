"""The agent-facing surface. What matters here is not that the tools work, but that
the ones that should not exist do not.
"""

import asyncio
import inspect

from propops import mcp_server


def _tools():
    return asyncio.run(mcp_server.mcp.list_tools())


def test_there_is_no_send_tool():
    """An agent cannot be prompt-injected into doing something the system cannot do."""
    names = {t.name for t in _tools()}
    assert not any("send" in name for name in names), names


def test_every_write_tool_requires_a_reviewer():
    """Reads are open because they change nothing. Writes must name whose authority
    they act on, and that name lands in the same audit trail as a human's."""
    for name in ("approve_enquiry", "edit_reply", "reject_enquiry"):
        params = inspect.signature(getattr(mcp_server, name)).parameters
        assert "reviewer" in params, name
        assert params["reviewer"].default is inspect.Parameter.empty, f"{name}: reviewer must be required"


def test_read_tools_need_no_attribution():
    for name in ("list_queue", "list_enquiries", "get_metrics", "get_evaluation"):
        assert "reviewer" not in inspect.signature(getattr(mcp_server, name)).parameters


def test_the_expected_tools_are_registered():
    names = {t.name for t in _tools()}
    assert names == {
        "list_queue", "get_enquiry", "list_enquiries", "get_metrics", "get_evaluation",
        "triage_preview", "approve_enquiry", "edit_reply", "reject_enquiry",
    }


def test_every_tool_is_documented():
    """These docstrings are what the agent reads to decide what to call."""
    for tool in _tools():
        assert tool.description and len(tool.description) > 40, tool.name
