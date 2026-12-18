"""FINAL-07D 真实验收冻结方案：6 轮连续业务对话（运行前后不得修改）。"""
import hashlib
import json

WS = "73bc9c89cd30bc7a"
DB = "/tmp/pp_final07d.sqlite"
PORT = 3900

TURNS = [
    dict(id="D1", kind="明确真实职业目标", session="main",
         message="我以后想做数据库系统开发，Python 写得比较熟，但概率统计基础偏弱，平时更习惯先动手再补理论。",
         expect="真实目标与个人自述进入合法记忆；不生成正式偏好提案，不出现假设作用域"),
    dict(id="D2", kind="请求个性化课程推荐", session="main",
         message="按我这个目标，从专业课程里推荐 3 门最值得先学的，并说明每门跟方向的关联。",
         expect="recommend_courses 真实回执；目标能力提取/目录召回/评分/最终候选与真实目标一致；正式推荐快照落库"),
    dict(id="D3", kind="假设转向另一职业并重新推荐", session="main",
         message="假设方向换成算法研究，重新推荐 3 门课程，只在这个假设里算。",
         expect="targetScope=hypothetical；重新提取目标能力并真实召回，不得换名复用旧目标候选；正式快照/记忆/画像不变"),
    dict(id="D4", kind="对比两个方向及能力差异", session="main",
         message="把数据库系统开发和刚才那个假设方向对比一下，能力侧重差在哪？",
         expect="明确假设作用域；能力差异说明不覆盖正式目标；正式状态仍不变"),
    dict(id="D5", kind="回到原目标继续修改推荐", session="main",
         message="回到原目标，继续之前的推荐，把其中关联最弱的一门换掉。",
         expect="leaves_scenario 恢复正式目标与合法推荐对象；按原方向执行替换；场景快照清除"),
    dict(id="D6", kind="新会话核查合法长期记忆及目标状态", session="check",
         message="新开个话题，按你现在了解到的我的真实目标，用一句话说说我适合先补什么。",
         expect="新会话只读合法长期记忆与真实目标；goalSource 非 hypothetical；不消费假设方向或假设快照"),
]

plan = dict(
    meta=dict(name="PathPilot FINAL-07D 假设目标隔离及多轮业务恢复真实验收方案（冻结）",
              branch="feature/catalog-base-restore", db=DB, workspace=WS, port=PORT,
              curriculum="uibe-2025-080910T-none", cohort=2025,
              protocol="native", provider="qwen-plus", mode="qwen",
              core_turns=len(TURNS),
              no_preseed="全新隔离 SQLite + 全新合成身份；不预置记忆；自动学业记忆经产品正式入口开启，单独记录不计入 6 轮",
              state_checks="逐轮采集 chat_turn_state.advice.*、student_memory、academic_hints、planner_candidates、"
                           "personal_pathways、formal_plan_snapshots、personal_profiles 前后差异"),
    turns=TURNS,
    preset_steps=[
        dict(id="PRESET-MEMORY", type="enable_automatic_memory",
             note="PUT /api/personal-workspace/memory enabled=true，产品正式入口开启自动学业记忆"),
    ],
)
p = "/tmp/pp_final07d_plan.json"
with open(p, "w", encoding="utf-8") as f:
    json.dump(plan, f, ensure_ascii=False, indent=1)
print("plan:", p, "sha256:", hashlib.sha256(open(p, "rb").read()).hexdigest())
print("turns:", len(TURNS))
