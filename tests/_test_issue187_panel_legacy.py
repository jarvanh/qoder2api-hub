"""#187: legacy built-in default password lock is explained, not mistaken for never-set."""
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
S = P.qoder_settings
declare_suite(__file__, ["qoder_proxy.py", "qoder_settings.py", "dashboard.html", "i18n/en.json"])


class Handler(P.Handler):
    def log_message(self, *args):
        pass


def status(store):
    with mock.patch.object(P, "ACCOUNTS_DIR", store), mock.patch.object(P, "PANEL", S.PanelSessions(lambda: store)):
        server = P.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            conn.request("GET", "/panel/status")
            response = conn.getresponse()
            body = json.loads(response.read())
            conn.close()
            return response.status, body
        finally:
            server.shutdown()
            server.server_close()
            worker.join(3)


with tempfile.TemporaryDirectory(prefix="q187-") as tmp:
    fresh = os.path.join(tmp, "fresh")
    os.makedirs(fresh)
    code, body = status(fresh)
    check("fresh install: locked but not labelled legacy default",
          code == 200 and body["panel_password_is_default"] is True
          and body["panel_password_legacy_default"] is False, body)
    check("fresh install helper is false", S.panel_password_legacy_default(fresh) is False)

    legacy = os.path.join(tmp, "legacy")
    os.makedirs(legacy)
    S.save(legacy, {"panel_password_default": True, "panel_password_hash": ""})
    code, body = status(legacy)
    check("old default admin marker: locked and reported as legacy default",
          code == 200 and body["panel_password_is_default"] is True
          and body["panel_password_legacy_default"] is True, body)
    check("legacy default cannot log in with admin",
          S.verify_panel_password(legacy, "admin") is False)

    S.set_panel_password(legacy, "fixture-unique-password-01")
    code, body = status(legacy)
    check("setting a custom password clears the lock and legacy marker",
          body["panel_password_is_default"] is False and body["panel_password_legacy_default"] is False
          and S.verify_panel_password(legacy, "fixture-unique-password-01"), body)
    check("same custom password survives a new session/instance after restart",
          S.PanelSessions(lambda: legacy).valid(S.PanelSessions(lambda: legacy).create()))

html = io.open(os.path.join(ROOT, "dashboard.html"), encoding="utf-8").read()
en = json.load(io.open(os.path.join(ROOT, "i18n", "en.json"), encoding="utf-8"))
legacy_msg = "旧版内置默认密码（admin）已停用：请在服务器终端设置新的自定义密码（至少 12 位），然后刷新本页。"
check("panel page explains why an old admin password no longer works",
      "panel_password_legacy_default" in html and legacy_msg in html)
check("legacy hint has an English translation", legacy_msg in en["messages"])
check("settings page shows legacy password state",
      "(旧版默认密码已停用)" in html and "(旧版默认密码已停用)" in en["messages"])

finish()
