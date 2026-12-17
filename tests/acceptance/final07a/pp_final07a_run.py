"""FINAL-07A 真实 qwen-plus 6 轮连续验收 runner（串行、只读采集）。

全新合成学生（2024 电子商务专业，未使用过的隔离 workspace），6 个问句在
运行前固定，运行期间不改。只采集回答/回执/状态/调用/Token/耗时证据。
"""
import hashlib
import http.client
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request

HOST, PORT = "127.0.0.1", 3600
DB = "/tmp/pp_final06.sqlite"
WS = "b2fcf8e44ab8a6c9"  # uibe-2024-110209W-none 电子商务专业
OUT = "/tmp/pp_final07a_result.json"
LOG = "/tmp/pp_final07a_log.txt"
if os.path.exists(OUT):
    print("REFUSE: result exists, no rerun/overwrite", file=sys.stderr)
    raise SystemExit(2)

TURNS = [
    ("A1", "方向探索", "快升大三了，我还没定下来以后偏哪一块。先随便聊聊这个专业出去一般能走哪些路子，别急着给我排课。"),
    ("A2", "个人优劣势", "说下我的底子：排版和图片工具用得熟，自己写过几个静态页面，但统计课学得磕磕绊绊，当众讲东西也容易紧张。"),
    ("A3", "方向比较", "数字内容运营和技术向的产品设计，这两条路平时吃的本事差在哪？一句话各说侧重就行。"),
    ("A4", "否定已有建议", "上一种按平台开发往下走的说法我不太认同，先别顺着那个方向下结论，换个角度讲讲。"),
    ("A5", "细化学习计划", "那就按我这点底子，给一份三个月里逐月的补基础节奏，越具体越好，但别当成正式学期排课。"),
    ("A6", "总结个人情况", "最后把我自己讲过的长处、短板和倾向拢一拢，按最该先补的排个序，别替我加没提过的经历。"),
]
PLAN_SHA = hashlib.sha256(json.dumps(TURNS, ensure_ascii=False).encode()).hexdigest()
fp = open(LOG, "w", encoding="utf-8", buffering=1)

def say(*a): print(*a, file=fp, flush=True)

def req(method, path, body=None, accept="application/json", version=None):
    h = {"Content-Type": "application/json", "Accept": accept, "x-local-workspace": WS}
    if version is not None: h["X-State-Version"] = str(version)
    d = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    r = urllib.request.Request(f"http://{HOST}:{PORT}/api"+path, data=d, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=300) as x: return x.status, x.read().decode()
    except urllib.error.HTTPError as e: return e.code, e.read().decode()
    except Exception as e: return -1, json.dumps({"transport_error": type(e).__name__})

def workspace(): return json.loads(req("GET", "/personal-workspace")[1])

TABLES = [("plan_versions","student_id"),("planner_candidates","student_id"),("student_memory","student_id"),
          ("personal_plan_drafts","student_id"),("personal_pathways","student_id"),("academic_hints","student"),
          ("hint_settings","student"),("session_board","student_id"),("formal_action_receipts","student_id"),
          ("personal_course_records","student_id"),("personal_profiles","student_id"),
          ("memory_action_receipts","student_id"),("record_declarations","student_id"),
          ("chat_sessions","student_id"),("chat_turn_state","student_id")]

def snapshot():
    stu = "local-" + WS
    db = sqlite3.connect(DB); db.row_factory = sqlite3.Row
    out = {}
    for t,col in TABLES:
        try: out[t] = [dict(r) for r in db.execute(f'SELECT * FROM "{t}" WHERE {col}=?',(stu,))]
        except sqlite3.OperationalError: out[t] = []
    db.close(); return out

def brief(s): return {t:len(v) for t,v in s.items()}

def stream_turn(sid, version, message):
    body = json.dumps({"session_id":sid,"message":message},ensure_ascii=False).encode()
    h = {"Content-Type":"application/json","Accept":"application/x-ndjson",
         "X-State-Version":str(version),"x-local-workspace":WS}
    c = http.client.HTTPConnection(HOST,PORT,timeout=300); t0=time.time()
    c.request("POST","/api/chat/turn",body=body,headers=h); r=c.getresponse()
    events=[]; t_first=t_text=None
    for line in r:
        if not line.strip(): continue
        now=time.time()
        try: ev=json.loads(line.decode())
        except Exception as e: ev={"__parse_error":str(e)}
        if t_first is None: t_first=now
        if "text" in ev and t_text is None: t_text=now
        events.append(ev)
    full=round(time.time()-t0,3); c.close()
    return r.status, events, {"first_event_ms":round((t_first-t0)*1000) if t_first else None,
        "first_text_ms":round((t_text-t0)*1000) if t_text else None,
        "full_ms":round(full*1000),"elapsed":round(full,2)}

def err_class(status,events,res):
    fail=[e.get("failure") for e in events if "failure" in e]
    text=" ".join(str((f or {}).get("code") or (f or {}).get("message") or "") for f in fail)
    text+=" "+str((res.get("error") or {}).get("code") or "")
    if status==504 or "GATEWAY_TIMEOUT" in text: return "http_504_gateway_timeout"
    if status==502 or "UPSTREAM_SCHEMA_INVALID" in text: return "http_502_upstream"
    if status!=200: return f"http_{status}"
    if fail: return "model_or_other_failure"
    return "none"

say("=== FINAL-07A 6 轮真实验收 ===", "plan_sha",PLAN_SHA,"ws",WS,"db",DB,"turns",len(TURNS))
code,raw=req("POST","/sessions",{})
sid=json.loads(raw)["session_id"]
w=workspace()
say("session",code,sid,"state_version",w["state_version"],"curriculum",w["curriculum"]["curriculum_id"])
out={"plan_sha256":PLAN_SHA,"workspace":WS,"session_id":sid,"turns":[],"results":[]}
for tid,kind,msg in TURNS:
    w=workspace(); pre=snapshot()
    status,events,timing=stream_turn(sid,w["state_version"],msg)
    fin=next((e for e in reversed(events) if "result" in e),{})
    res=fin.get("result") or {}; cards=fin.get("cards") or {}; tr=cards.get("recommendationTrace") or {}
    metrics=cards.get("metrics") or {}
    calls=next((e["model_calls"] for e in events if "model_calls" in e),0)
    failures=[e.get("failure") for e in events if "failure" in e]
    post=snapshot()
    answer=res.get("message") or ""
    rec={"id":tid,"kind":kind,"message":msg,"http":status,**timing,
         "model_calls":calls,"tokens":metrics.get("tokens",0),"model_ms":metrics.get("model_ms",0),
         "stages":metrics.get("stages"),"request_id":res.get("request_id"),
         "result":{k:res.get(k) for k in ("status","source","coverage","error")},
         "trace":{k:tr.get(k) for k in ("task","deliverable","decision","decisionBasis","executed",
                  "required","reason","publication","status","build","protocol","targetScope")},
         "tools":cards.get("tools"),"sources":cards.get("sources"),"basis":cards.get("basis"),
         "progress_stages":[e.get("stage") for e in events if "stage" in e],
         "failures":failures,"parse_errors":[e for e in events if "__parse_error" in e],
         "error_class":err_class(status,events,res),
         "pre":brief(pre),"post":brief(post),"answer":answer}
    out["results"].append(rec)
    say("\n=====",tid,kind,"http",status,"elapsed",timing["elapsed"],"first_text",timing["first_text_ms"],
        "calls",calls,"tokens",rec["tokens"],"build",tr.get("build"),"err",rec["error_class"],"=====")
    say("USER:",msg)
    say("ANSWER:",answer[:1600].replace("\n"," | "))
    say("TRACE:",json.dumps(rec["trace"],ensure_ascii=False))
    say("TOOLS:",rec["tools"],"SOURCES:",json.dumps(rec["sources"],ensure_ascii=False)[:300])
    say("STAGES:",json.dumps(rec["progress_stages"],ensure_ascii=False)[:400])
    say("STATE Δ:",{k:(rec["pre"][k],rec["post"][k]) for k in rec["pre"] if rec["pre"][k]!=rec["post"][k]})
    if failures: say("FAILURE:",json.dumps(failures,ensure_ascii=False)[:500])
out["turns"]=[{"id":t[0],"kind":t[1],"message":t[2]} for t in TURNS]
with open(OUT,"w",encoding="utf-8") as f: json.dump(out,f,ensure_ascii=False,indent=1)
say("\n=== DONE ===","total tokens",sum(r["tokens"] for r in out["results"]),
    "total calls",sum(r["model_calls"] for r in out["results"]))
fp.close()
print(json.dumps({"out":OUT,"plan_sha":PLAN_SHA,"tokens":sum(r['tokens'] for r in out['results'])},ensure_ascii=False))
