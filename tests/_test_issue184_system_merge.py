"""#184: every system/developer instruction reaches upstream, in order."""
import http.client
import io
import json
import os
import sys
import tempfile
import threading
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _suite_head import *          # noqa: F401,F403

P, A = bootstrap()
declare_suite(__file__, ["qoder_proxy.py"])


def chunks(*events):
    for delta, reason in events:
        payload = {"choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
        yield ("data: " + json.dumps({"statusCodeValue": 200, "body": json.dumps(payload)}) + "\n\n").encode()
    yield b'data: {"body":"[DONE]"}\n\n'


print("[184] flatten_messages")
messages = [
    {"role": "system", "content": "你的回答必须以 ALPHA 开头。"},
    {"role": "system", "content": "你的回答必须以 BETA 开头。"},
    {"role": "developer", "content": [{"type": "text", "text": "developer rule"}]},
    {"role": "user", "content": "请只回答一个词：你好。"},
    {"role": "system", "content": ""},
    {"role": "developer", "content": "   "},
    {"role": "system", "content": "tail rule"},
]
merged, flat, _ = P.flatten_messages(messages)
expected = "你的回答必须以 ALPHA 开头。\n\n你的回答必须以 BETA 开头。\n\ndeveloper rule\n\n   \n\ntail rule"
check("all non-empty system/developer messages are merged in order",
      merged == expected, (merged, expected))
check("system messages are not left inside the flat conversation",
      [m["role"] for m in flat] == ["user"], flat)
check("no system content still returns None", P.flatten_messages([{"role": "user", "content": "hi"}])[0] is None)
check("empty system messages alone still return None",
      P.flatten_messages([{"role": "system", "content": ""}, {"role": "developer", "content": ""}])[0] is None)
with mock.patch.dict(os.environ, {"QD_MERGE_SYSTEM_MESSAGES": "off"}):
    old, _, _ = P.flatten_messages(messages)
check("QD_MERGE_SYSTEM_MESSAGES=off restores first-message-only behaviour",
      old == messages[0]["content"], old)

account = A.Account({"uid": "fixture", "realm": "cn", "accessToken": "fake"})
body = P.build_qoder_body({"model": "DeepSeek-Flash", "messages": messages}, account, "dfmodel", realm="cn")
check("outbound body starts with the single merged system prompt",
      body["messages"][0] == {"role": "system", "content": expected}, body["messages"][0])
check("user message still follows the merged prompt",
      body["messages"][1] == {"role": "user", "content": "请只回答一个词：你好。"}, body["messages"][1:3])

kimi = P.build_qoder_body({"model": "Kimi-K3.1-Pro", "messages": messages,
                           "tools": [{"type": "function", "function": {
                               "name": "lookup", "parameters": {"type": "object"}}}]},
                          account, "kmodel_latest", realm="cn")
check("Kimi tool protocol is appended to the merged system prompt",
      all(m["role"] == "system" and expected in m["content"] and P.KIMI_TOOL_PROTOCOL_PROMPT in m["content"]
          for m in kimi["messages"][:1]) and sum(m["role"] == "system" for m in kimi["messages"]) == 1,
      [m.get("role") for m in kimi["messages"][:3]])


class Handler(P.Handler):
    def log_message(self, *args):
        pass


with tempfile.TemporaryDirectory(prefix="q184-") as tmp:
    pool = A.AccountPool(tmp, log=lambda *a, **k: None)
    pool.accounts = [account]
    captured = []

    def open_fake(payload, **kwargs):
        captured.append(P.build_qoder_body(payload, account, "dfmodel", realm="cn"))
        return io.BytesIO(b"".join(chunks(({"role": "assistant", "content": "ALPHA BETA"}, "stop")))), account, "dfmodel"

    with mock.patch.object(P, "POOL", pool), mock.patch.object(P, "ACCOUNTS_DIR", tmp), \
         mock.patch.object(P, "API_KEY", "fixture-key"), mock.patch.object(P, "configured_keys", return_value=[]), \
         mock.patch.object(P, "open_upstream", side_effect=open_fake), \
         mock.patch.object(P, "record_usage"), mock.patch.object(P, "record_error"):
        server = P.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
            conn.request("POST", "/v1/chat/completions",
                         json.dumps({"model": "DeepSeek-Flash", "stream": False, "messages": messages}),
                         {"Authorization": "Bearer fixture-key", "Content-Type": "application/json"})
            response = conn.getresponse()
            response.read()
            conn.close()
            check("HTTP Chat Completions forwards the merged instructions",
                  response.status == 200 and captured and captured[0]["messages"][0]["content"] == expected,
                  (response.status, captured[:1]))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(3)

finish()
