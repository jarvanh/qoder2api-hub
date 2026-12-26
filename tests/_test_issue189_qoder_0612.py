# -*- coding: utf-8 -*-
"""issue #189：Qoder 桌面端 0.6.12（worker runtime 1.2.2-hotfix.2）协议对齐。

    python tests/_test_issue189_qoder_0612.py

覆盖（全部离线）：
  1. COSY_VERSION 默认 1.2.2-hotfix.2（QD_COSY_VERSION 可覆盖）；
     默认 app 档案 ClientType=10 / Business-Product=app / Scene=app / Data-Policy=disagree；
     QD_COSY_PROFILE=cli 回退旧 CLI 1.1.75 头形态。
  2. 请求头两套形状：
     - 聊天（sse）：无 cosy-clientip；cosy-machinetoken/type 来自已缓存 UMID 或账号派生值；
       有缓存 machineCode 时带 cosy-machinecode；带 machineos/machinehostname；
       带 x-model-key/x-model-source。
     - 模型清单等（非 sse）：cosy-clientip=machineId，cosy-machinetoken=machineId，
       cosy-machinetype=5，不带 machinehostname。
     - headers() 只读身份缓存，绝不触发 native_machine_identity 子进程（冷启动性能回归）。
  3. 请求体：session_type=app、business.product=app、business.version=COSY_VERSION。
  4. 网关地址：国际版首选 https://api.qoder.sh（回退 api3/api2/api1）；CN 仍 gateway.qoder.com.cn；
     openapi_candidates 含新版回退顺序。
  5. 模型清单 v3：_read_dynamic_models_v3 用原始 Bearer access_token 请求
     /qsvr/api/v3/model/list?categories=qcode；解析 qcode；与 v2 合并时 v3 条目优先、
     v2 补全（v3 仅 3 个编程模型、v2 全量 16 个，合并不缩水）；v3 失败回退 v2；
     企业 VPC 不调用 v3。
  6. 排队协议：queue/status 状态解析（含嵌套/字符串 JSON），状态就绪判定，
     ask/finish 租约释放请求编码（{payload, encodeVersion:"1"} + qoder_encode），
     QD_QUEUE_PROTOCOL=0 时退回纯 sleep。
"""
import copy
import io
import json
import os
import sys
import types
import urllib.parse
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _suite_head import *  # noqa: F401,F403

P, A = bootstrap()
declare_suite(__file__, ["qoder_proxy.py", "qoder_accounts.py", "qoder_sign.py"])

import qoder_sign as S

print("[1] 版本与默认档案")
check("COSY_VERSION 默认 1.2.2-hotfix.2",
      S.COSY_VERSION == "1.2.2-hotfix.2", S.COSY_VERSION)
check("COSY_CLIENT_TYPE 默认 10（桌面 app）",
      S.COSY_CLIENT_TYPE == "10", S.COSY_CLIENT_TYPE)
check("COSY_PROFILE 默认 app",
      S.COSY_PROFILE == "app", S.COSY_PROFILE)
check("QD_COSY_VERSION 覆盖仍有效",
      "QD_COSY_VERSION" in open(os.path.join(ROOT, "qoder_sign.py"), encoding="utf-8").read())

print("[2] 请求头：聊天（sse）与模型清单（非 sse）")
sess = S.CosySession(uid="uid-189", nickname="tester", access_token="dt-x",
                     refresh_token="drt-y", realm="cn")
chat_url = "https://gateway.qoder.com.cn" + P.CHAT_PATH
body = S.qoder_encode(b'{"x":1}')
with mock.patch.object(A, "cached_machine_identity", return_value={}):
    h_sse = sess.headers(body, chat_url, model_key="dfmodel", sse=True)
    h_api = sess.headers(body, "https://gateway.qoder.com.cn" + P.MODELS_PATH, sse=False,
                         accept="application/json")
check("聊天头：app 档案字段齐全",
      h_sse.get("cosy-clienttype") == "10"
      and h_sse.get("cosy-version") == S.COSY_VERSION
      and h_sse.get("cosy-business-product") == "app"
      and h_sse.get("cosy-business-type") == "agent"
      and h_sse.get("cosy-scene") == "app"
      and h_sse.get("cosy-data-policy") == "disagree",
      {k: h_sse.get(k) for k in ("cosy-clienttype", "cosy-version", "cosy-business-product", "cosy-scene", "cosy-data-policy")})
check("聊天头：无 cosy-clientip（Magpie chatHeaders 删除）",
      "cosy-clientip" not in h_sse, sorted(h_sse))
check("聊天头：回落账号派生 machinetoken/type（无原生缓存时）",
      h_sse.get("cosy-machinetoken") == sess.machine_token
      and h_sse.get("cosy-machinetype") == sess.machine_type,
      (h_sse.get("cosy-machinetoken"), h_sse.get("cosy-machinetype")))
check("聊天头：无 machinecode 时不伪造该头",
      "cosy-machinecode" not in h_sse, sorted(h_sse))
check("聊天头：带 machineos + machinehostname（DESKTOP- 派生）",
      h_sse.get("cosy-machineos") == S.COSY_MACHINE_OS
      and h_sse.get("cosy-machinehostname", "").startswith("DESKTOP-"),
      (h_sse.get("cosy-machineos"), h_sse.get("cosy-machinehostname")))
check("聊天头：x-model-key / x-model-source / no-cache / accept",
      h_sse.get("x-model-key") == "dfmodel"
      and h_sse.get("x-model-source") == "system"
      and h_sse.get("cache-control") == "no-cache"
      and h_sse.get("accept") == "text/event-stream",
      {k: h_sse.get(k) for k in ("x-model-key", "x-model-source", "cache-control", "accept")})
check("模型清单头：cosy-clientip=machineId（Magpie cosyHeaders）",
      h_api.get("cosy-clientip") == sess.machine_id, h_api.get("cosy-clientip"))
check("模型清单头：token=machineId、type=5",
      h_api.get("cosy-machinetoken") == sess.machine_id
      and h_api.get("cosy-machinetype") == "5",
      (h_api.get("cosy-machinetoken"), h_api.get("cosy-machinetype")))
check("模型清单头：带 machineos、不带 machinehostname",
      h_api.get("cosy-machineos") == S.COSY_MACHINE_OS
      and "cosy-machinehostname" not in h_api, sorted(h_api))
check("模型清单头：不带 x-model-key",
      "x-model-key" not in h_api, sorted(h_api))

print("[3] 原生 UMID 身份优先（只读缓存）")
_fake_ident = {"machineToken": "native-token-189", "machineType": "native-type-189",
               "machineCode": "native-code-189"}
with mock.patch.object(A, "cached_machine_identity", return_value=_fake_ident):
    h_native = sess.headers(body, chat_url, model_key="dfmodel", sse=True)
check("聊天头：有缓存时用原生 machineToken/Type/Code",
      h_native.get("cosy-machinetoken") == "native-token-189"
      and h_native.get("cosy-machinetype") == "native-type-189"
      and h_native.get("cosy-machinecode") == "native-code-189",
      {k: h_native.get(k) for k in ("cosy-machinetoken", "cosy-machinetype", "cosy-machinecode")})
with mock.patch.object(A, "native_machine_identity",
                       side_effect=AssertionError("headers() must not spawn runtime-info")):
    _hc = sess.headers(body, chat_url, model_key="dfmodel", sse=True)
check("headers() 不触达 native_machine_identity（热路径不启动子进程）",
      _hc.get("cosy-version") == S.COSY_VERSION)

print("[4] QD_COSY_PROFILE=cli 回退旧形态")
with mock.patch.object(S, "COSY_PROFILE", "cli"):
    h_cli = sess.headers(body, chat_url, model_key="dfmodel", sse=True)
check("cli 档案：product=cli / scene=assistant / disagree->agree / 有 clientip",
      h_cli.get("cosy-business-product") == "cli"
      and h_cli.get("cosy-scene") == "assistant"
      and h_cli.get("cosy-data-policy") == "agree"
      and h_cli.get("cosy-clientip") == "169.254.198.161"
      and h_cli.get("user-agent") == "undici",
      {k: h_cli.get(k) for k in ("cosy-business-product", "cosy-scene", "cosy-data-policy", "cosy-clientip")})

print("[5] 请求体：session_type / business.product / business.version")
with tempfile.TemporaryDirectory() as _d:
    _saved = (P.ACCOUNTS_DIR, dict(P._models_cache), dict(P._offline_models_cache))
    try:
        P.ACCOUNTS_DIR = _d
        _acc = A.Account({"uid": "body-189", "realm": "cn", "accessToken": "dt-x"})
        _b = P.build_qoder_body({"model": "DeepSeek-Flash",
                                 "messages": [{"role": "user", "content": "hi"}]},
                                _acc, "dfmodel", realm="cn")
        check("session_type=app", _b.get("session_type") == "app", _b.get("session_type"))
        check("business.product=app", (_b.get("business") or {}).get("product") == "app",
              (_b.get("business") or {}).get("product"))
        check("business.version=COSY_VERSION",
              (_b.get("business") or {}).get("version") == S.COSY_VERSION,
              (_b.get("business") or {}).get("version"))
    finally:
        P.ACCOUNTS_DIR = _saved[0]
        P._models_cache.clear(); P._models_cache.update(_saved[1])
        P._offline_models_cache.clear(); P._offline_models_cache.update(_saved[2])

print("[6] 网关与 openapi 候选")
_intl_gw = A.gateway_candidates("intl")
check("国际版首选 api.qoder.sh，回退 api3/api2/api1",
      _intl_gw == ["https://api.qoder.sh", "https://api3.qoder.sh",
                   "https://api2.qoder.sh", "https://api1.qoder.sh"], _intl_gw)
check("CN 网关仍为 gateway.qoder.com.cn",
      A.gateway_candidates("cn") == ["https://gateway.qoder.com.cn"],
      A.gateway_candidates("cn"))
_intl_open = A.openapi_candidates("intl")
check("国际版 openapi 首选 https://api.qoder.sh（0.6.12 站点表）",
      _intl_open and _intl_open[0] == "https://api.qoder.sh", _intl_open[:4])
check("国际版 openapi 保留旧 openapi.qoder.sh 回退",
      "https://openapi.qoder.sh" in _intl_open, _intl_open[:5])
_cn_open = A.openapi_candidates("cn")
check("CN openapi_candidates 优先 openapi.qoder.com.cn 并含 gateway 回退",
      _cn_open[0] == "https://openapi.qoder.com.cn"
      and "https://gateway.qoder.com.cn" in _cn_open, _cn_open)

print("[7] 模型清单 v3（qsvr，原始 Bearer）")
_reqs = []

class _Resp(object):
    def __init__(self, payload):
        self._data = json.dumps(payload).encode("utf-8")
    def read(self, n=None):
        return self._data
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False

_v3_payload = {"qcode": [
    {"key": "qmodel_latest", "display_name": "Qwen4-Max", "enable": False,
     "is_reasoning": True, "max_input_tokens": 1000000, "price_factor": 0.4},
    {"key": "qfmodel", "display_name": "Qwen3.8-Flash", "enable": False,
     "is_reasoning": True, "max_input_tokens": 180000, "price_factor": 0.1},
]}
_v3_acc = A.Account({"uid": "v3-189", "realm": "cn", "accessToken": "dt-v3-189"})


def _fake_urlopen(req, timeout=None, **kw):
    _reqs.append({"url": req.full_url if hasattr(req, "full_url") else str(req),
                  "headers": dict(req.headers or {}), "method": req.get_method() if hasattr(req, "get_method") else "GET"})
    return _Resp(_v3_payload)


class _FakeOpener(object):
    def open(self, req, timeout=None):
        return _fake_urlopen(req, timeout)


with mock.patch.object(P.qoder_accounts, "_opener_for_request", return_value=_FakeOpener()), \
        mock.patch.object(P, "validate_public_http_url", side_effect=lambda x: x), \
        mock.patch.object(P, "gateway_candidates", return_value=["https://gateway.qoder.com.cn"]):
    _rows = P._read_dynamic_models_v3("cn", _v3_acc)
check("v3 解析 qcode -> [(key, meta)]", [k for k, _ in _rows] == ["qmodel_latest", "qfmodel"], _rows)
check("v3 保留零/假值并补 id/name/display_name",
      _rows[0][1].get("enable") is False and _rows[0][1].get("id") == "qmodel_latest"
      and _rows[0][1].get("name") == "Qwen4-Max", _rows[0][1])
check("v3 请求 URL 为 /qsvr/api/v3/model/list?categories=qcode",
      _reqs and _reqs[0]["url"] == "https://gateway.qoder.com.cn/qsvr/api/v3/model/list?categories=qcode",
      _reqs[:1])
check("v3 使用原始访问令牌 Bearer（非 COSY 签名）",
      _reqs[0]["headers"].get("Authorization") == "Bearer dt-v3-189"
      or _reqs[0]["headers"].get("authorization") == "Bearer dt-v3-189",
      list(_reqs[0]["headers"].items())[:6])
check("v3 带 Cosy-ClientType/Version/MachineOS/MachineId",
      str(_reqs[0]["headers"].get("Cosy-clienttype") or _reqs[0]["headers"].get("Cosy-ClientType")) == "10"
      and (_reqs[0]["headers"].get("Cosy-version") or _reqs[0]["headers"].get("Cosy-Version")) == S.COSY_VERSION
      and bool(_reqs[0]["headers"].get("Cosy-machineos") or _reqs[0]["headers"].get("Cosy-MachineOS"))
      and bool(_reqs[0]["headers"].get("Cosy-machineid") or _reqs[0]["headers"].get("Cosy-MachineId")),
      {k: v for k, v in _reqs[0]["headers"].items() if k.lower().startswith("cosy")})

print("[8] v3 + v2 合并：v3 优先、v2 补全、不缩水")
_v3 = [("qmodel_latest", {"key": "qmodel_latest", "display_name": "Qwen4-Max(v3)", "enable": False}),
       ("qfmodel", {"key": "qfmodel", "display_name": "Qwen3.8-Flash(v3)"})]
_v2 = [("auto", {"key": "auto"}), ("qmodel_latest", {"key": "qmodel_latest", "display_name": "old"}),
       ("dfmodel", {"key": "dfmodel"}), ("qfmodel", {"key": "qfmodel", "display_name": "old"})]
with mock.patch.object(P, "_read_dynamic_models_v3", return_value=_v3), \
        mock.patch.object(P, "_read_dynamic_models_v2", return_value=_v2), \
        mock.patch.object(P, "POOL", types.SimpleNamespace(pick=lambda **k: _v3_acc)):
    _merged = P.read_dynamic_models("cn")
check("合并后模型数不缩水且 v3 优先", [k for k, _ in _merged] == ["qmodel_latest", "qfmodel", "auto", "dfmodel"],
      [k for k, _ in _merged])
check("同名条目采用 v3 字段（Qwen4-Max(v3)）",
      dict(_merged)["qmodel_latest"]["display_name"] == "Qwen4-Max(v3)",
      dict(_merged)["qmodel_latest"])
with mock.patch.object(P, "_read_dynamic_models_v3", return_value=[]), \
        mock.patch.object(P, "_read_dynamic_models_v2", return_value=_v2), \
        mock.patch.object(P, "POOL", types.SimpleNamespace(pick=lambda **k: _v3_acc)):
    _fallback = P.read_dynamic_models("cn")
check("v3 失败（空）时回退 v2 全量", _fallback == _v2, _fallback)
_vpc_acc = types.SimpleNamespace(uid="vpc189", realm="cn", access_token="x", realm_config=lambda: {"vpc_instance": "acme"})
check("企业 VPC 账号不调用公网 v3", P._read_dynamic_models_v3("cn", _vpc_acc) == [])

print("[9] 排队协议：状态解析 / 就绪判定 / 租约释放")
_st1 = json.dumps({"subCode": "RESOURCE_LIMIT", "isQueued": True, "modelKey": "dfmodel",
                   "queueType": "p4", "queueCount": 3, "retryAfterSeconds": 30,
                   "serviceAvailable": True, "errorCode": 0})
_q1 = P._queue_state_from_payload(_st1)
check("状态解析：isQueued/queueType/queueCount/retryAfter/服务可用",
      _q1 == {"isQueued": True, "serviceAvailable": True, "modelKey": "dfmodel",
              "queueType": "p4", "subCode": "RESOURCE_LIMIT", "queueCount": 3,
              "retryAfterSeconds": 30}, _q1)
_st2 = json.dumps({"data": {"result": {"message": json.dumps({"isQueued": "false", "serviceAvailable": "true"})}}})
_q2 = P._queue_state_from_payload(_st2)
check("嵌套/字符串布尔值解析：isQueued=false 就绪",
      _q2.get("isQueued") is False and _q2.get("serviceAvailable") is True, _q2)
_q3 = P._queue_state_from_payload('{"ok": true}')
check("非队列响应返回 None", _q3 is None, _q3)
_q4 = P._queue_state_from_payload({"isQueued": True, "queueCount": 999999999})
check("越界 queueCount 不采纳", "queueCount" not in _q4, _q4)

_fin_calls = []
_fin_acc = A.Account({"uid": "fin-189", "realm": "cn", "accessToken": "dt-fin-189"})
_fake_sess = types.SimpleNamespace(headers=lambda *a, **k: {"x": "1"})
def _fake_open(req, timeout=None):
    _fin_calls.append({"url": req.full_url, "method": req.get_method(), "data": req.data,
                       "headers": {k.lower(): v for k, v in (req.headers or {}).items()}})
    return _Resp({})
with mock.patch.object(P, "SESSIONS", types.SimpleNamespace(get=lambda a: _fake_sess)), \
        mock.patch.object(P, "validate_public_http_url", side_effect=lambda x: x), \
        mock.patch.object(P, "gateway_candidates", return_value=["https://gateway.qoder.com.cn"]), \
        mock.patch.object(P.urllib.request, "urlopen", side_effect=_fake_open):
    _fin_ok = P._queue_finish_lease(_fin_acc, "dfmodel", "rs-189", int(time.time() * 1000) - 2500)
check("ask/finish 返回成功", _fin_ok is True, _fin_ok)
check("ask/finish 方法 POST、URL 带 Encode=1",
      _fin_calls and _fin_calls[0]["method"] == "POST"
      and _fin_calls[0]["url"] == "https://gateway.qoder.com.cn/algo/api/v2/service/ask/finish?Encode=1",
      _fin_calls[:1])
try:
    _wire_words = S.qoder_decode(_fin_calls[0]["data"].decode("utf-8"))
    _wire_obj = json.loads(_wire_words)
    _inner = json.loads(_wire_obj.get("payload"))
    _fin_shape_ok = (_wire_obj.get("encodeVersion") == "1"
                     and _inner.get("model_key") == "dfmodel"
                     and _inner.get("request_set_id") == "rs-189"
                     and _inner.get("user_id") == "fin-189"
                     and isinstance(_inner.get("time_consumed"), int)
                     and _inner["time_consumed"] >= 2000)
except Exception as _exc:
    _fin_shape_ok = False
    _inner = repr(_exc)
check("ask/finish 请求体 = qoder_encode({payload, encodeVersion:'1'})", _fin_shape_ok, _inner)
check("ask/finish 无 request_set_id 时不发请求", P._queue_finish_lease(_fin_acc, "dfmodel", "", 0) is False)

print("[10] queue/status 请求形状与 _queue_wait_step")
_st_calls = []
class _FakeSess(object):
    def headers(self, *a, **k):
        return {"content-type": "application/json", "x-base": "1"}
def _fake_status_urlopen(req, timeout=None):
    _st_calls.append({"url": req.full_url, "method": req.get_method(),
                      "headers": {k.lower(): v for k, v in (req.headers or {}).items()}})
    return _Resp({"isQueued": False, "serviceAvailable": True, "modelKey": "dfmodel", "queueType": "p4", "retryAfterSeconds": 0})
with mock.patch.object(P, "SESSIONS", types.SimpleNamespace(get=lambda a: _FakeSess())), \
        mock.patch.object(P, "validate_public_http_url", side_effect=lambda x: x), \
        mock.patch.object(P, "gateway_candidates", return_value=["https://gateway.qoder.com.cn"]), \
        mock.patch.object(P.urllib.request, "urlopen", side_effect=_fake_status_urlopen):
    _st = P._queue_status_request(_fin_acc, "rs-190", "dfmodel", "p4", "rid-190", "sid-190")
check("queue/status 解析就绪状态", _st and _st.get("isQueued") is False, _st)
_qurl = urllib.parse.urlsplit(_st_calls[0]["url"])
check("queue/status 方法 GET、路径与查询参数正确",
      _st_calls[0]["method"] == "GET"
      and _qurl.path == "/algo/api/v2/service/ask/queue/status"
      and urllib.parse.parse_qs(_qurl.query) == {"requestSetId": ["rs-190"], "modelKey": ["dfmodel"], "queueType": ["p4"]},
      _st_calls[0])
check("queue/status 带 X-Request-ID / X-Session-ID 且无 content-type",
      _st_calls[0]["headers"].get("X-Request-ID".lower()) == "rid-190"
      and _st_calls[0]["headers"].get("X-Session-ID".lower()) == "sid-190"
      and "content-type" not in _st_calls[0]["headers"], _st_calls[0]["headers"])
# _queue_wait_step: first status ready -> True, no sleep
with mock.patch.object(P, "_queue_status_request", return_value={"isQueued": False, "serviceAvailable": True}), \
        mock.patch.object(P.time, "sleep") as _slp:
    _ready = P._queue_wait_step(_fin_acc, "dfmodel", "rs-190", "rid-190", "sid-190",
                                {"queueType": "p4", "retryAfterSeconds": 0}, 5)
check("_queue_wait_step：状态就绪立即返回 True 且不 sleep", _ready is True and not _slp.called, _ready)
# protocol disabled -> pure sleep
with mock.patch.object(P, "_queue_protocol_enabled", return_value=False), \
        mock.patch.object(P, "_queue_status_request", side_effect=AssertionError("should not poll")), \
        mock.patch.object(P.time, "sleep") as _slp2:
    _r = P._queue_wait_step(_fin_acc, "dfmodel", "rs-190", "rid-190", "sid-190", {}, 2)
check("QD_QUEUE_PROTOCOL=0：退回纯 sleep，不轮询", _r is False and _slp2.called, _r)

finish()
