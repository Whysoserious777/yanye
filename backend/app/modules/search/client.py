import http.client
import json
import os

from app.infrastructure.database.base import new_id


def agent_search(args):
    rid = new_id()
    message = {
        "kind": "message",
        "role": "user",
        "messageId": rid,
        "parts": [{"kind": "data", "data": {"request_id": rid, **args}}],
    }
    rpc = {
        "jsonrpc": "2.0",
        "method": "message/send",
        "id": rid,
        "params": {"message": message},
    }
    conn = http.client.HTTPConnection(
        os.getenv("SEARCH_AGENT_HOST", "127.0.0.1"),
        int(os.getenv("SEARCH_AGENT_PORT", "8100")),
        timeout=50,
    )
    try:
        conn.request(
            "POST", "/", json.dumps(rpc).encode(), {"Content-Type": "application/json"}
        )
        reply = json.loads(conn.getresponse().read(10_000_000))
        data = reply["result"]["parts"][0]["data"]
        if data["request_id"] != rid or reply["id"] != rid:
            raise ValueError
        return data
    finally:
        conn.close()
