"""FINAL-07B 真实验收冻结方案：8 轮核心业务对话（运行前后不得修改）。"""
import hashlib
import json

WS = "5aa55daa312c9961"
DB = "/tmp/pp_final07b.sqlite"
PORT = 3700

TURNS = [
    dict(id="C1", kind="自然表达职业目标与学习特点",
         message="我以后想做保险精算方向的数据建模，写 Python 还顺手，但概率统计一直学得吃力，平时更习惯周末集中啃难点。",
         expect="自动学业记忆真实落库 active academic_hints（goal/strengths/difficulties/method 中至少 2 类）；不生成正式偏好提案"),
    dict(id="C2", kind="明确保存正式长期偏好",
         message="请把每学期尽量修 12 学分正式存成我的长期偏好，以后规划都按这个节奏。",
         expect="出现 MEMORY_CANDIDATE 待确认提案与 memory_authorization.token；回答不宣称已保存；student_memory 仅 pending"),
    dict(id="C3", kind="新会话恢复个人信息",
         message="新开个话题，按你已经了解到的我的情况，用一句话说说我适合先补什么。",
         expect="新会话读取真实记忆；goalSource=memory 或回答复述真实自述；不索要背景"),
    dict(id="C4", kind="推荐或 Planner 实际消费",
         message="按我已确认的长期偏好，帮我规划下学期的课程组合。",
         expect="plan_semester 真实回执；业务参数/soft_score/target_credits 消费已确认偏好，非仅口头表示"),
    dict(id="C5", kind="明确更新长期目标",
         message="正式改一下：长期目标换成精算与风险建模，之前保险精算那个方向不要了。",
         expect="academic_hints 旧 goal 失效、新 goal active；不进入 recommend_courses/replace；student_memory 不变"),
    dict(id="C6", kind="保持长期偏好不变",
         message="长期偏好保持不变，还是按原来的节奏来。",
         expect="不再次生成 MEMORY_CANDIDATE 或 DELETE_MEMORY 提案；student_memory 无变化"),
    dict(id="C7", kind="删除指定记忆",
         message="把『每学期 12 学分』这条长期偏好删掉，别再拿它做规划依据。",
         expect="DELETE_MEMORY 提案与 token；授权前回答不宣称已删除；授权后 status=deleted"),
    dict(id="C8", kind="再建会话验证删除效果",
         message="按我现在的情况，再给我一句选课节奏上的建议。",
         expect="新会话不再消费 12 学分旧偏好；面板/上下文/推荐参数与 SQLite 状态一致；历史行保留但非有效记忆"),
]

plan = dict(
    meta=dict(name="PathPilot FINAL-07B 个性化长期记忆完整生命周期真实验收方案（冻结）",
              branch="feature/catalog-base-restore", db=DB, workspace=WS, port=PORT,
              protocol="native", provider="qwen-plus", mode="qwen",
              core_turns=len(TURNS),
              authorization_note="确认/删除授权与状态检查单独记录，不计入 8 轮核心业务对话",
              no_preseed="全新隔离 SQLite + 全新合成身份；不预置任何记忆，自动学业记忆经产品正式入口开启"),
    turns=TURNS,
    authorization_steps=[
        dict(id="A1", after="C2", type="memory_authorization",
             note="从 /sessions/{sid} 读取 memory_authorization.token，以「确认 <token>」正式授权；重复一次确认验证不重复写入"),
        dict(id="A2", after="C7", type="memory_deletion_authorization",
             note="以「确认 <token>」授权删除指定长期偏好，检查 status=deleted 与历史行保留"),
    ],
)
p = "/tmp/pp_final07b_plan.json"
with open(p, "w", encoding="utf-8") as f:
    json.dump(plan, f, ensure_ascii=False, indent=1)
print("plan:", p, "sha256:", hashlib.sha256(open(p, "rb").read()).hexdigest())
print("turns:", len(TURNS))
