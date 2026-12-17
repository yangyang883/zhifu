"""FINAL-07B 补充复验（单独记录、不覆盖首次 8 轮结果、不计入核心业务对话）。

针对首次验收 C6「保持不变被判推荐生成」的共性修复，在隔离库上做一次
状态级复验：检查 trace、真实工具回执、卡片与 SQLite 状态。
"""
import hashlib
import http.client
import json
import os
import sqlite3
import time
import urllib.request

HOST, PORT = "127.0.0.1", 3700
WS = "5aa55daa312c9961"
DB = "/tmp/pp_final07b.sqlite"
OUT = "/tmp/pp_final07b_recheck.json"
MESSAGE = "长期偏好保持不变，还是按原来的节奏来。"
if os.path.exists(OUT):
    print("REFUSE: recheck result exists", flush=True)
    raise SystemExit(2)


def req(method, path, body=None, accept="application/json", version=None):
    h = {"Content-Type": "application/json", "Accept": accept, "x-local-workspace": WS}
    if version is not None:
        h["X-State-Version"] = str(version)
    d = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(f"http://{HOST}:{PORT}/api" + path, data=d, headers=h, method=method)
    with urllib.request.urlopen(r, timeout=300) as x:
        return x.status, x.read().decode()


def snapshot():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    stu = "local-" + WS
    out = {}
    for t, col in (("student_memory", "student_id"), ("academic_hints", "student"),
                   ("memory_action_receipts", "student_id"), ("session_board", "student_id")):
        out[t] = [dict(r) for r in db.execute(f'SELECT * FROM "{t}" WHERE {col}=?', (stu,))]
    db.close()
    return out


w = json.loads(req("GET", "/personal-workspace")[1])
code, raw = req("POST", "/sessions", {})
sid = json.loads(raw)["session_id"]
pre = snapshot()
body = json.dumps({"session_id": sid, "message": MESSAGE}, ensure_ascii=False).encode()
h = {"Content-Type": "application/json", "Accept": "application/x-ndjson",
     "X-State-Version": str(w["state_version"]), "x-local-workspace": WS}
c = http.client.HTTPConnection(HOST, PORT, timeout=300)
t0 = time.time()
c.request("POST", "/api/chat/turn", body=body, headers=h)
r = c.getresponse()
events = []
for line in r:
    if line.strip():
        events.append(json.loads(line.decode()))
elapsed = round(time.time() - t0, 2)
c.close()
fin = next((e for e in reversed(events) if "result" in e), {})
res = fin.get("result") or {}
cards = fin.get("cards") or {}
tr = cards.get("recommendationTrace") or {}
metrics = cards.get("metrics") or {}
out = dict(message=MESSAGE, session_id=sid, http=r.status, elapsed=elapsed,
           tokens=metrics.get("tokens", 0),
           model_calls=next((e["model_calls"] for e in events if "model_calls" in e), 0),
           stages=metrics.get("stages"), request_id=res.get("request_id"),
           trace={k: tr.get(k) for k in ("task", "deliverable", "decision", "decisionBasis",
                                         "memoryOperation", "memorySubject", "build", "publication")},
           tools=cards.get("tools"), cards_keys=sorted(cards.keys()),
           has_recommendation_card="recommend_courses" in cards,
           answer=res.get("message") or "",
           board=json.loads(req("GET", f"/sessions/{sid}")[1]),
           pre=pre, post=snapshot())
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print(json.dumps({k: out[k] for k in ("http", "elapsed", "tokens", "model_calls", "trace",
                                      "tools", "has_recommendation_card", "request_id")},
                 ensure_ascii=False))
print("answer:", out["answer"][:400])
