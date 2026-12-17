"""FINAL-07B 删除后状态检查（只读，无模型调用，单独记录）。

按用户要求逐层核对：数据库、会话缓存、个人画像、推荐参数、Planner 输入、
模型上下文，以及「历史信息」与「有效记忆」的区别。
"""
import json
import sqlite3

from backend.app.chat_context import ChatContextBuilder
from backend.app.db.connection import connect
from backend.app.memory.service import MemoryService

WS = "5aa55daa312c9961"
STU = "local-" + WS
DB = "/tmp/pp_final07b.sqlite"
result = json.load(open("/tmp/pp_final07b_result.json", encoding="utf-8"))
recheck = json.load(open("/tmp/pp_final07b_recheck.json", encoding="utf-8"))
sid = result["sessions"]["C8"]
out = dict(student=STU, session=sid)

db = sqlite3.connect(DB)
db.row_factory = sqlite3.Row
out["database"] = dict(
    student_memory=[dict(r) for r in db.execute(
        "SELECT memory_id,category,status,content,revision,curriculum_fk FROM student_memory WHERE student_id=?", (STU,))],
    memory_action_receipts=[dict(r) for r in db.execute(
        "SELECT operation,memory_id,applied_at FROM memory_action_receipts WHERE student_id=?", (STU,))],
    academic_hints=[dict(r) for r in db.execute(
        "SELECT kind,value,status,version FROM academic_hints WHERE student=?", (STU,))],
    personal_profiles=[dict(r) for r in db.execute(
        "SELECT * FROM personal_profiles WHERE student_id=?", (STU,))],
    chat_turn_state=[dict(r) for r in db.execute(
        "SELECT * FROM chat_turn_state WHERE student_id=?", (STU,))],
    session_board=[dict(r) for r in db.execute(
        "SELECT turn,state_version,substr(payload,1,240) AS payload_head FROM session_board WHERE student_id=?", (STU,))],
)
db.close()

with connect(DB) as c:
    ctx = ChatContextBuilder(c).build(trusted_student_id=STU, session_id=sid, request_id="state-check")
    out["effective_state"] = [item.model_dump(mode="json") for item in ctx.effective_state]
    out["effective_preferences"] = [m.model_dump(mode="json") for m in MemoryService(c).effective_preferences(ctx)]

out["recommendation_parameter_consumption"] = dict(
    before_delete=result["results"][5]["cards"].get("recommend_courses", {}).get("stated_background"),
    after_delete_answer=result["results"][7]["answer"],
    c8_tools=result["results"][7]["tools"],
    c8_board_memories=result["results"][7]["board_after"]["memories"],
)
out["recheck"] = dict(trace=recheck["trace"], tools=recheck["tools"],
                      has_recommendation_card=recheck["has_recommendation_card"])
# 判定：旧偏好（target_credits=12）不再作为有效偏好出现在任何消费层
old = "target_credits"
out["checks"] = dict(
    db_status_deleted=all(r["status"] == "deleted" for r in out["database"]["student_memory"]),
    history_row_preserved=len(out["database"]["student_memory"]) == 1,
    receipts_no_duplicate=len({(r["operation"], r["memory_id"]) for r in out["database"]["memory_action_receipts"]}) == 2,
    effective_state_without_old_preference=not any(item["key"] == old for item in out["effective_state"]),
    effective_preferences_empty=out["effective_preferences"] == [],
    board_without_old_preference=out["c8_board_memories"] if "c8_board_memories" in out else [],
    answer_without_old_credit="12 学分" not in out["recommendation_parameter_consumption"]["after_delete_answer"]
    and "12学分" not in out["recommendation_parameter_consumption"]["after_delete_answer"],
    new_goal_active=any(r["kind"] == "goal" and r["value"] == "精算与风险建模" and r["status"] == "active"
                        for r in out["database"]["academic_hints"]),
    recheck_no_recommendation=not recheck["has_recommendation_card"] and not recheck["tools"],
)
out["checks"]["board_without_old_preference"] = len(result["results"][7]["board_after"]["memories"]) == 0
with open("/tmp/pp_final07b_state_check.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print(json.dumps({k: v for k, v in out.items() if k in ("checks", "effective_state", "effective_preferences")},
                 ensure_ascii=False, indent=1))
