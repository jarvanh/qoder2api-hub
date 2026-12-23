"""#188 follow-up: credit-weighted routing must keep fixed-weight distribution intact."""
import collections
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _suite_head import *          # noqa: F401,F403

P, A = bootstrap()
import qoder_routing as R

declare_suite(__file__, ["qoder_routing.py"])


def fresh_pool(credits_a=30, credits_b=20):
    tmp = tempfile.mkdtemp(prefix="qd-r188-")
    pool = A.AccountPool(tmp, log=lambda *a, **k: None)
    for uid, credits in (("a", credits_a), ("b", credits_b)):
        acc = A.Account({"uid": uid, "realm": "cn", "accessToken": "FAKE"})
        acc.enabled = True
        acc.expires_at = 0
        acc.credits = {"remain": credits, "remain_effective": credits}
        pool.accounts.append(acc)
    return tmp, pool


def decision(tmp, pool, strategy, affinity, unknown=1):
    tiers = R.normalize_tiers([{"id": "t1", "name": "main", "accounts": ["a", "b"],
                                "weights": {"a": 3, "b": 1}}])
    policy = R.normalize_policy({"strategy": strategy, "session_affinity": affinity,
                                 "unknown_credit_weight": unknown})
    cfg = {"rules": [], "tiers": tiers, "policy": policy, "configured": True, "board_enabled": True}
    return R.resolve(tmp, pool.accounts, "Qwen", explicit_realm="cn", config=cfg)


print("[188] fixed-weight round robin is not keyed by session")
for affinity in (True, False):
    tmp, pool = fresh_pool()
    R._SELECTOR_STATE.clear()
    d = decision(tmp, pool, "weighted-round-robin", affinity)
    counts = collections.Counter(R.pick(pool, d, "cn", "Qwen", session_key="new-%d" % i).uid for i in range(40))
    check("weighted-round-robin affinity=%s: 40 new sessions distribute 30:10" % affinity,
          counts == {"a": 30, "b": 10}, dict(counts))

print("[188] credit-weighted distribution")
for affinity in (True, False):
    tmp, pool = fresh_pool()
    R._SELECTOR_STATE.clear()
    d = decision(tmp, pool, "credit-weighted-round-robin", affinity)
    counts = collections.Counter(R.pick(pool, d, "cn", "Qwen", session_key="new-%d" % i).uid for i in range(110))
    check("credit-weighted affinity=%s: effective weights 90:20 distribute exactly" % affinity,
          counts == {"a": 90, "b": 20}, dict(counts))

tmp, pool = fresh_pool()
R._SELECTOR_STATE.clear()
d = decision(tmp, pool, "credit-weighted-round-robin", True)
first = R.pick(pool, d, "cn", "Qwen", session_key="sticky")
check("a bound session keeps its account while its weight is positive",
      all(R.pick(pool, d, "cn", "Qwen", session_key="sticky").uid == first.uid for _ in range(5)), first.uid)
pool.get(first.uid).credits = {"remain": 0, "remain_effective": 0}
check("a bound session moves away when its account balance reaches zero",
      all(R.pick(pool, d, "cn", "Qwen", session_key="sticky").uid != first.uid for _ in range(4)), first.uid)
pool.get("a").credits = {"remain": 0, "remain_effective": 0}
pool.get("b").credits = {"remain": 5, "remain_effective": 5}
check("updated balance snapshot changes subsequent picks", R.pick(pool, d, "cn", "Qwen", session_key="after").uid == "b")
check("preview reports the new effective weight from cache",
      R.preview(tmp, pool.accounts, "Qwen", realm="cn", config={
          "rules": [], "tiers": d["tiers"], "policy": d["policy"], "configured": True,
          "board_enabled": True})["tiers"][0]["members"][1]["effective_weight"] == 5)

print("[188] unknown / degenerate balance")
tmp, pool = fresh_pool()
R._SELECTOR_STATE.clear()
a, b = pool.get("a"), pool.get("b")
a.credits = {"remain": 0, "remain_effective": 0, "size": 0, "exceeded": True,
             "expires_at": 253402214400}
check("degenerate all-zero ledger is unknown, not exhausted",
      R._credit_weight(a, 5) == (None, 5) and R._ledger_unknown(a.credits) is True)
d = decision(tmp, pool, "credit-weighted-round-robin", False, unknown=0)
check("unknown_credit_weight=0 pauses an unknown-balance account",
      all(R.pick(pool, d, "cn", "Qwen").uid == "b" for _ in range(4)))
d = decision(tmp, pool, "credit-weighted-round-robin", False, unknown=2)
check("positive unknown weight keeps it eligible and multiplied by fixed weight",
      R._weights(d["tiers"][0], [a], "credit-weighted-round-robin", 2) == {"a": 6})
check("a real zero balance still pauses under positive unknown weight",
      (setattr(a, "credits", {"remain": 0, "remain_effective": 0, "exceeded": True}),
       R.pick(pool, d, "cn", "Qwen").uid)[1] == "b")
check("old saved policy without unknown_credit_weight defaults to 1",
      R.normalize_policy({"strategy": "round-robin", "session_affinity": True})["unknown_credit_weight"] == 1)

finish()
