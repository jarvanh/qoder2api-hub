"""#185: recent tool results stay complete and the omission marker is tool-neutral."""
import os
import sys
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _suite_head import *          # noqa: F401,F403

P, A = bootstrap()
declare_suite(__file__, ["qoder_proxy.py"])


def big(seed, lines=140):
    return "".join("line-%04d: %s\n" % (seed * 1000 + i, "x" * 60) for i in range(lines))


def history(extra_user=False):
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "start"}]
    for i in range(1, 6):
        msgs.append({"role": "assistant", "content": "",
                     "tool_calls": [{"id": "call_%d" % i, "type": "function",
                                     "function": {"name": "read_resource", "arguments": "{}"}}]})
        msgs.append({"role": "tool", "tool_call_id": "call_%d" % i,
                     "name": "read_resource", "content": big(i)})
    if extra_user:
        msgs.append({"role": "user", "content": "follow up"})
    return msgs


def results(messages, structured=False):
    _sys, flat, _ = P.flatten_messages(messages, structured=structured)
    return [m for m in flat if m.get("role") == "tool" or
            (m.get("role") == "user" and "[工具结果" in (m.get("content") or ""))]

print("[185] 默认保护最近 3 条")
check("default scope is tail with 3 protected results",
      P._tool_result_scope() == ("tail", 3) and P.TOOL_RESULT_KEEP_TAIL_DEFAULT == 3,
      P._tool_result_scope())
for structured in (False, True):
    rows = results(history(), structured)
    sizes = [len(m["content"]) for m in rows]
    check("structured=%s: first two results are shortened" % structured,
          sizes[0] < 8000 and sizes[1] < 8000, sizes)
    check("structured=%s: the three most recent results stay complete" % structured,
          all(s > 8000 for s in sizes[2:]), sizes)
    check("structured=%s: every shortened result carries the marker" % structured,
          all("已省略中间内容" in m["content"] for m in rows[:2])
          and not any("已省略中间内容" in m["content"] for m in rows[2:]))

with mock.patch.dict(os.environ, {"QD_TOOL_RESULT_KEEP_TAIL": "1"}):
    sizes = [len(m["content"]) for m in results(history())]
    one_scope = P._tool_result_scope()
check("QD_TOOL_RESULT_KEEP_TAIL=1 still protects only the last result",
      sum(s > 8000 for s in sizes) == 1 and one_scope == ("tail", 1), (sizes, one_scope))
with mock.patch.dict(os.environ, {"QD_TOOL_RESULT_KEEP": "0"}):
    sizes = [len(m["content"]) for m in results(history())]
check("QD_TOOL_RESULT_KEEP=0 disables truncation for every historical result",
      all(s > 8000 for s in sizes), sizes)
with mock.patch.dict(os.environ, {"QD_TOOL_RESULT_SCOPE": "all"}):
    sizes = [len(m["content"]) for m in results(history())]
check("QD_TOOL_RESULT_SCOPE=all still shortens every result", all(s < 8000 for s in sizes), sizes)

print("[185] 中性标记与缓存稳定")
shrunk = P._shrink_tool_result(big(1), 2000)
check("marker no longer assumes the tool was a command", "命令" not in shrunk)
check("marker is fixed text without counts", "已省略中间内容" in shrunk and "字符历史" not in shrunk)
a = results(history(False), True)
c = results(history(True), True)[:len(a)]
check("history bytes stay identical when a user message is appended (prefix cache)",
      [m["content"] for m in a] == [m["content"] for m in c])
with mock.patch.dict(os.environ, {"QD_TOOL_RESULT_KEEP_TAIL": "3"}):
    a2 = results(history(False), False)
    c2 = results(history(True), False)[:len(a2)]
check("unstructured history bytes stay identical when a user message is appended",
      [m["content"] for m in a2] == [m["content"] for m in c2])

finish()
