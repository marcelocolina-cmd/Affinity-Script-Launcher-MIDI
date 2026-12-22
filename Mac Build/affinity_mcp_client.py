#!/usr/bin/env python3
"""
Small CLI to communicate with Affinity's MCP (legacy SSE) connector and launch Affinity scripts.

Requirements:
  - Affinity (with MCP/connector enabled) running on this machine.
  - Python 3 (stdlib only).

Examples:
  python affinity_mcp_client.py list-tools
  python affinity_mcp_client.py run-script "C:/path/to/script.js"
  python affinity_mcp_client.py call run_script --arg path="C:/path/to/script.js"
  python affinity_mcp_client.py raw '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'

The program connects to Affinity's SSE endpoint (default ::1:6767/sse), performs the MCP
initialize handshake, then executes the requested command.
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import threading
import time
from typing import Any

DEFAULT_HOST = "::1"
DEFAULT_PORT = 6767
DEFAULT_SSE_PATH = "/sse"
CONNECT_TIMEOUT = 10
POST_TIMEOUT = 300
CALL_TIMEOUT = 300


class AffinityMCPClient:
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, sse_path: str = DEFAULT_SSE_PATH):
        self.host = host
        self.port = port
        self.sse_path = sse_path
        self.sse_conn: http.client.HTTPConnection | None = None
        self.sse_resp: http.client.HTTPResponse | None = None
        self.endpoint: str | None = None
        self._lock = threading.Lock()
        self._responses: dict[Any, dict] = {}
        self._events: dict[Any, threading.Event] = {}
        self._reader: threading.Thread | None = None
        self._stop = threading.Event()
        self._next_id = 1

    def connect(self) -> None:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=CONNECT_TIMEOUT)
        conn.request("GET", self.sse_path, headers={"Accept": "text/event-stream", "Cache-Control": "no-cache"})
        resp = conn.getresponse()
        if resp.status != 200:
            body = resp.read(500).decode("utf-8", "replace")
            conn.close()
            raise RuntimeError(f"GET {self.sse_path} returned HTTP {resp.status}: {body}")

        event = None
        data: list[str] = []
        endpoint = None
        # Read until we get the endpoint event.
        while True:
            raw = resp.readline()
            if not raw:
                conn.close()
                raise EOFError("SSE stream closed before endpoint event")
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line == "":
                if event == "endpoint" and data:
                    endpoint = "".join(data).strip()
                    break
                event = None
                data = []
            elif line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].lstrip())

        if not endpoint:
            conn.close()
            raise RuntimeError("No endpoint event received from Affinity SSE stream")

        try:
            conn.sock.settimeout(None)  # type: ignore[union-attr]
        except Exception:
            pass

        self.sse_conn = conn
        self.sse_resp = resp
        self.endpoint = endpoint
        self._reader = threading.Thread(target=self._read_sse, name="affinity-sse-reader", daemon=True)
        self._reader.start()

    def close(self) -> None:
        self._stop.set()
        try:
            if self.sse_conn:
                self.sse_conn.close()
        except Exception:
            pass

    def _read_sse(self) -> None:
        assert self.sse_resp is not None
        event = None
        data: list[str] = []
        while not self._stop.is_set():
            try:
                raw = self.sse_resp.readline()
            except Exception:
                return
            if not raw:
                return
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line == "":
                if data:
                    payload = "".join(data).strip()
                    if (event is None or event == "message") and payload.startswith("{"):
                        try:
                            msg = json.loads(payload)
                        except Exception:
                            msg = None
                        if isinstance(msg, dict) and "id" in msg and ("result" in msg or "error" in msg):
                            msg_id = msg["id"]
                            with self._lock:
                                self._responses[msg_id] = msg
                                ev = self._events.get(msg_id)
                            if ev:
                                ev.set()
                        # Notifications / other messages are ignored by this simple client.
                event = None
                data = []
            elif line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].lstrip())

    def _post(self, payload: dict) -> dict | None:
        if not self.endpoint:
            raise RuntimeError("Not connected (no endpoint)")
        body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        conn = http.client.HTTPConnection(self.host, self.port, timeout=POST_TIMEOUT)
        try:
            conn.request(
                "POST",
                self.endpoint,
                body=body,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json, text/event-stream",
                },
            )
            resp = conn.getresponse()
            raw = resp.read()
            content_type = resp.getheader("Content-Type", "") or ""
            if resp.status >= 400:
                raise RuntimeError(
                    f"POST {self.endpoint} failed with HTTP {resp.status}: {raw[:500].decode('utf-8', 'replace')}"
                )
            if raw and content_type.startswith("application/json"):
                try:
                    return json.loads(raw.decode("utf-8"))
                except Exception:
                    return None
            # For 202/empty or SSE-delivered responses, the answer arrives on the SSE stream.
            return None
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def request(self, method: str, params: dict | None = None, *, msg_id: Any = None, timeout: float = CALL_TIMEOUT) -> dict:
        if msg_id is None:
            msg_id = self._next_id
            self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id, "method": method}
        if params is not None:
            payload["params"] = params
        ev = threading.Event()
        with self._lock:
            self._events[msg_id] = ev
        direct = self._post(payload)
        if isinstance(direct, dict) and direct.get("id") == msg_id:
            with self._lock:
                self._events.pop(msg_id, None)
            return direct
        if not ev.wait(timeout):
            with self._lock:
                self._events.pop(msg_id, None)
            raise TimeoutError(f"Timed out waiting for response to {method} (id={msg_id})")
        with self._lock:
            self._events.pop(msg_id, None)
            resp = self._responses.pop(msg_id, None)
        if resp is None:
            raise RuntimeError(f"Missing response for {method} (id={msg_id})")
        return resp

    def notify(self, method: str, params: dict | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._post(payload)

    def initialize(self) -> dict:
        res = self.request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "affinity-mcp-client", "version": "1.0"},
            },
            msg_id=1,
        )
        # Best-effort initialized notification (some servers require it).
        try:
            self.notify("notifications/initialized", {})
        except Exception:
            pass
        return res


def _print_json(obj: Any) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def cmd_list_tools(client: AffinityMCPClient, _args: argparse.Namespace) -> int:
    res = client.request("tools/list", {})
    _print_json(res)
    # Also print a friendly summary to stderr.
    tools = ((res.get("result") or {}).get("tools") or []) if isinstance(res, dict) else []
    if tools:
        sys.stderr.write(f"\nFound {len(tools)} tool(s):\n")
        for t in tools:
            name = t.get("name")
            desc = (t.get("description") or "").strip().replace("\n", " ")
            if len(desc) > 120:
                desc = desc[:117] + "..."
            sys.stderr.write(f"  - {name}: {desc}\n")
    return 0


def _extract_tools(client: AffinityMCPClient) -> list[dict]:
    res = client.request("tools/list", {})
    return ((res.get("result") or {}).get("tools") or []) if isinstance(res, dict) else []


def _pick_script_tool(tools: list[dict]) -> dict | None:
    # Prefer obvious names.
    preferred = [
        "run_script", "execute_script", "launch_script", "run_affinity_script",
        "execute_affinity_script", "script_run", "run", "execute",
        "runScript", "executeScript", "launchScript",
    ]
    by_name = {t.get("name"): t for t in tools}
    for name in preferred:
        if name in by_name:
            return by_name[name]
    # Fallback: any tool whose name/description mentions script.
    for t in tools:
        hay = ((t.get("name") or "") + " " + (t.get("description") or "")).lower()
        if "script" in hay and ("run" in hay or "launch" in hay or "execute" in hay or "open" in hay):
            return t
    for t in tools:
        hay = ((t.get("name") or "") + " " + (t.get("description") or "")).lower()
        if "script" in hay:
            return t
    return None


def _build_script_arguments(tool: dict, script_path: str) -> dict:
    schema = tool.get("inputSchema") or {}
    props = schema.get("properties") or {}
    required = schema.get("required") or []
    # Common property names for a script path.
    candidates = ["path", "script", "scriptPath", "script_path", "file", "filePath", "file_path", "filename", "code", "source"]
    for key in candidates:
        if key in props:
            # Heuristic: if the key is 'code'/'source', read the file contents.
            if key in ("code", "source") and not script_path.lstrip().startswith(("{", "[")):
                try:
                    with open(script_path, "r", encoding="utf-8") as f:
                        return {key: f.read()}
                except Exception:
                    pass
            return {key: script_path}
    # If there's exactly one required string-like property, use it.
    if len(required) == 1 and required[0] in props:
        return {required[0]: script_path}
    # If there's exactly one property total, use it.
    if len(props) == 1:
        only = next(iter(props.keys()))
        return {only: script_path}
    # Last resort: try 'path'.
    return {"path": script_path}


def cmd_run_script(client: AffinityMCPClient, args: argparse.Namespace) -> int:
    tools = _extract_tools(client)
    tool = None
    if args.tool:
        tool = next((t for t in tools if t.get("name") == args.tool), None)
        if tool is None:
            sys.stderr.write(f"Tool '{args.tool}' not found. Available tools:\n")
            for t in tools:
                sys.stderr.write(f"  - {t.get('name')}\n")
            return 2
    else:
        tool = _pick_script_tool(tools)
        if tool is None:
            sys.stderr.write("Could not auto-detect a script-launch tool. Use `list-tools` and then `call <tool> --arg key=value`.\n")
            if tools:
                sys.stderr.write("Available tools:\n")
                for t in tools:
                    sys.stderr.write(f"  - {t.get('name')}\n")
            return 2

    tool_name = tool["name"]
    tool_args = _build_script_arguments(tool, args.script)
    # Allow explicit overrides/additions.
    for item in (args.arg or []):
        if "=" not in item:
            sys.stderr.write(f"Invalid --arg '{item}' (expected key=value)\n")
            return 2
        k, v = item.split("=", 1)
        tool_args[k] = _coerce_value(v)

    sys.stderr.write(f"Calling tool: {tool_name}\n")
    sys.stderr.write(f"Arguments: {json.dumps(tool_args, ensure_ascii=False)[:2000]}\n")
    res = client.request("tools/call", {"name": tool_name, "arguments": tool_args}, timeout=args.timeout)
    _print_json(res)
    if isinstance(res, dict) and res.get("error"):
        return 1
    # MCP tool result can also encode an error.
    result = res.get("result") if isinstance(res, dict) else None
    if isinstance(result, dict) and result.get("isError"):
        return 1
    return 0


def _coerce_value(v: str) -> Any:
    # Try JSON for numbers/bools/objects/null; fallback to string.
    try:
        return json.loads(v)
    except Exception:
        return v


def cmd_call(client: AffinityMCPClient, args: argparse.Namespace) -> int:
    tool_args: dict[str, Any] = {}
    for item in (args.arg or []):
        if "=" not in item:
            sys.stderr.write(f"Invalid --arg '{item}' (expected key=value)\n")
            return 2
        k, v = item.split("=", 1)
        tool_args[k] = _coerce_value(v)
    res = client.request("tools/call", {"name": args.tool, "arguments": tool_args}, timeout=args.timeout)
    _print_json(res)
    if isinstance(res, dict) and res.get("error"):
        return 1
    result = res.get("result") if isinstance(res, dict) else None
    if isinstance(result, dict) and result.get("isError"):
        return 1
    return 0


def cmd_raw(client: AffinityMCPClient, args: argparse.Namespace) -> int:
    payload = json.loads(args.json)
    if not isinstance(payload, dict):
        raise SystemExit("Raw JSON must be an object")
    # If it looks like a request with id, send as request and wait via SSE/direct.
    if "method" in payload and "id" in payload:
        msg_id = payload["id"]
        method = payload["method"]
        params = payload.get("params")
        # Use our request() so we can wait on SSE if needed.
        res = client.request(method, params, msg_id=msg_id, timeout=args.timeout)
        _print_json(res)
        return 0
    # Otherwise post as-is (notification/response).
    direct = client._post(payload)
    if direct is not None:
        _print_json(direct)
    else:
        print("Posted (no direct JSON response).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Communicate with Affinity via MCP (SSE) and launch scripts.")
    p.add_argument("--host", default=DEFAULT_HOST, help="Affinity MCP host (default: %(default)s)")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help="Affinity MCP port (default: %(default)s)")
    p.add_argument("--sse-path", default=DEFAULT_SSE_PATH, help="SSE path (default: %(default)s)")
    p.add_argument("--timeout", type=float, default=CALL_TIMEOUT, help="Timeout in seconds for a tool call (default: %(default)s)")

    sub = p.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list-tools", help="List MCP tools exposed by Affinity")
    p_list.set_defaults(func=cmd_list_tools)

    p_run = sub.add_parser("run-script", help="Launch an Affinity script (auto-detects the script tool)")
    p_run.add_argument("script", help="Path to the .js/.jsx script file")
    p_run.add_argument("--tool", help="Tool name to use (overrides auto-detection)")
    p_run.add_argument("--arg", action="append", help="Extra tool argument as key=value (value parsed as JSON when possible). Can be repeated.")
    p_run.set_defaults(func=cmd_run_script)

    p_call = sub.add_parser("call", help="Call an MCP tool by name")
    p_call.add_argument("tool", help="Tool name")
    p_call.add_argument("--arg", action="append", help="Tool argument as key=value (value parsed as JSON when possible). Can be repeated.")
    p_call.set_defaults(func=cmd_call)

    p_raw = sub.add_parser("raw", help="Send a raw JSON-RPC message")
    p_raw.add_argument("json", help="JSON-RPC object as a string")
    p_raw.set_defaults(func=cmd_raw)

    return p


def main(argv: list[str]) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    client = AffinityMCPClient(host=args.host, port=args.port, sse_path=args.sse_path)
    try:
        client.connect()
    except Exception as e:
        sys.stderr.write(
            "Could not connect to Affinity MCP at "
            f"http://{args.host}:{args.port}{args.sse_path}\n"
            f"Error: {e}\n\n"
            "Make sure Affinity is running and its MCP/connector is enabled.\n"
        )
        return 1

    try:
        init = client.initialize()
        # Show server info on stderr for visibility.
        server = (init.get("result") or {}).get("serverInfo") if isinstance(init, dict) else None
        if server:
            sys.stderr.write(f"Connected to MCP server: {server.get('name')} {server.get('version','')}\n")
        return args.func(client, args)
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
