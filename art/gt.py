"""Помощник вызова MCP-инструментов GPTunneL.
Использование: GPT_TOKEN=... python gt.py <method> '<json-params>'
"""
import json, os, sys, urllib.request

URL = "https://gptunnel.com/mcp"

def rpc(method, params, _id=1):
    body = json.dumps({"jsonrpc": "2.0", "id": _id, "method": method, "params": params}).encode()
    req = urllib.request.Request(URL, data=body, headers={
        "Authorization": "Bearer " + os.environ["GPT_TOKEN"],
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    })
    with urllib.request.urlopen(req, timeout=120) as resp:
        text = resp.read().decode()
    # SSE-формат: строки вида 'data: {...}'
    for line in text.splitlines():
        if line.startswith("data:"):
            payload = json.loads(line[5:].strip())
            if "error" in payload:
                raise RuntimeError(f"RPC error: {payload['error']}")
            return payload.get("result", payload)
    raise RuntimeError("no data in response: " + text[:500])

def tool(name, arguments):
    return rpc("tools/call", {"name": name, "arguments": arguments})

if __name__ == "__main__":
    method = sys.argv[1]
    params = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    if method == "call":
        name, arguments = params["name"], params.get("arguments", {})
        out = tool(name, arguments)
    else:
        out = rpc(method, params)
    print(json.dumps(out, ensure_ascii=False, indent=1))
