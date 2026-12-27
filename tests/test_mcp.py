import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from cassette.mcp_server import mcp

TOOLS = {"validate_design", "compare_screens", "make_splits", "export", "trace_provenance", "upgrade_design"}


def _payload(result) -> dict:
    return json.loads(result.content[0].text)


async def test_tools_registered():
    tools = {t.name for t in await mcp.list_tools()}
    assert TOOLS <= tools


async def test_call_tools_in_process(good_design, rpe1_design, tmp_path):
    v = _payload(await mcp.call_tool("validate_design", {"path": str(good_design)}))
    assert v["ok"] is True
    c = _payload(await mcp.call_tool("compare_screens", {"paths": [str(good_design), str(rpe1_design)]}))
    assert "cell_line" in c["differ"]
    s = _payload(await mcp.call_tool("make_splits", {"path": str(good_design), "output_path": str(tmp_path / "s.csv")}))
    assert s["leakage_check"] == "passed" and (tmp_path / "s.csv").exists()
    e = _payload(await mcp.call_tool("export", {"input_path": str(good_design), "output_path": str(tmp_path / "o.parquet")}))
    assert e["manifest"]["tool"] == "cassette"
    assert e["manifest"]["schema_version"] == 2 and "field_provenance" in e["manifest"]
    assert v["schema_version"] == 1 and v["field_provenance"]["cell_line"]["status"] == "read"
    u = _payload(await mcp.call_tool("upgrade_design", {"path": str(good_design), "output_path": str(tmp_path / "v2.csv")}))
    assert u["to_version"] == 2 and (tmp_path / "v2.csv").exists()
    bad = _payload(await mcp.call_tool("upgrade_design", {"path": str(good_design), "output_path": str(good_design)}))
    assert bad["ok"] is False


async def test_tool_errors_are_returned_not_raised(good_design):
    s = _payload(await mcp.call_tool("make_splits", {"path": str(good_design), "holdout_by": "donor"}))
    assert s["ok"] is False and "donor" in s["message"]


async def test_stdio_server_end_to_end(good_design):
    params = StdioServerParameters(command=sys.executable, args=["-m", "cassette.mcp_server"])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.server_info.name == "cassette"
            tools = await session.list_tools()
            assert TOOLS <= {t.name for t in tools.tools}
            result = await session.call_tool("validate_design", {"path": str(good_design)})
            assert json.loads(result.content[0].text)["ok"] is True


async def test_overwrite_is_refused_through_mcp(good_design, tmp_path):
    args = {"input_path": str(good_design), "output_path": str(tmp_path / "o.parquet")}
    assert "manifest" in _payload(await mcp.call_tool("export", args))
    refused = _payload(await mcp.call_tool("export", args))
    assert refused["ok"] is False and "already exists" in refused["message"]
    assert "manifest" in _payload(await mcp.call_tool("export", {**args, "overwrite": True}))
    up = {"path": str(good_design), "output_path": str(tmp_path / "v2.csv")}
    assert _payload(await mcp.call_tool("upgrade_design", up))["to_version"] == 2
    assert _payload(await mcp.call_tool("upgrade_design", up))["ok"] is False
    assert _payload(await mcp.call_tool("upgrade_design", {**up, "overwrite": True}))["to_version"] == 2


def test_cassette_mcp_help_prints_help_and_exits():
    import subprocess

    for flag in ("--help", "-h"):
        done = subprocess.run([sys.executable, "-m", "cassette.mcp_server", flag], capture_output=True, text=True, timeout=60)
        assert done.returncode == 0 and "usage: cassette-mcp" in done.stdout
    done = subprocess.run([sys.executable, "-m", "cassette.mcp_server", "--version"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and done.stdout.startswith("cassette ")
