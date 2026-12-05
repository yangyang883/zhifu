"""智辅（PathPilot）软约束评分模块（D5 并在 ISSUE-02 中修正缺失时间中性分计分）。

第一版实现三项软偏好评分，仅用于候选排序，绝不用于淘汰候选方案：
1. TARGET_CREDITS（学分接近目标）
2. AVOID_EARLY_MORNING（避开早八）
3. FREE_FRIDAY_AFTERNOON（周五下午空闲）

核心原则：
- 仅在所有候选课程均具备已核实（VERIFIED）且非空的上课时间时，才按实际排课对早八和周五下午计分；
- 任一课程缺少已核实上课时间时，已启用的时间偏好项记入 unknown_items，并按中性分 NEUTRAL_UNKNOWN_SCORE（50.0）
  计入总分，避免数据缺失的候选通过缩小分母获得隐性高分优势；
- 评分结果明确区分实际得分（item_scores）与中性分计入项（neutral_scored_items），
  说明文字写明按中性分计入且待核实，绝不输出“无早八”或“无时间冲突”。
"""

from __future__ import annotations

from planning.contracts import (
    CurriculumContext,
    Offering,
    PlanCandidate,
    PlanRequest,
    SoftScoreResult,
)

# 早八节次范围：第 1-2 节（对应现有 fixture 中 time_slots 1-14 节次编号）
EARLY_MORNING_PERIODS: tuple[int, ...] = (1, 2)

# 周五星期编号（1=周一 ... 5=周五 ... 7=周日）
FRIDAY_DAY_OF_WEEK: int = 5

# 周五下午节次范围：第 5-10 节（午休后下午课程时段）
FRIDAY_AFTERNOON_PERIODS: tuple[int, ...] = (5, 6, 7, 8, 9, 10)

# 无法判断的评分项默认中性分（ISSUE-02）：按全部启用评分项计算总分时使用，避免缺失数据反超已核实方案
NEUTRAL_UNKNOWN_SCORE: float = 50.0

# 三项软约束默认等权配置（按全部启用评分项的权重归一化计算总分，范围 0-100）
SOFT_SCORE_WEIGHTS: dict[str, float] = {
    "TARGET_CREDITS": 1.0,
    "AVOID_EARLY_MORNING": 1.0,
    "FREE_FRIDAY_AFTERNOON": 1.0,
}

# 单项扣分步长常量（分值越高表示偏好满足度越好，满分 100.0）
CREDIT_DIFF_PENALTY_PER_CREDIT: float = 15.0
EARLY_MORNING_PENALTY_PER_PERIOD: float = 25.0
FRIDAY_AFTERNOON_PENALTY_PER_PERIOD: float = 25.0


def _resolve_verified_offerings(
    candidate: PlanCandidate,
    target_cid: str,
    context: CurriculumContext,
) -> tuple[dict[str, Offering], list[str], bool]:
    """解析候选课程对应的已核实教学班。"""
    offerings_by_course: dict[str, list[Offering]] = {}
    for off in context.offerings:
        if (
            off.curriculum_id == target_cid
            and off.evidence_state == "VERIFIED"
            and len(off.time_slots) > 0
        ):
            offerings_by_course.setdefault(off.course_code, []).append(off)

    verified_map: dict[str, Offering] = {}
    missing_codes: list[str] = []
    any_simulated = context.is_simulated

    for code in candidate.course_codes:
        valid_offs = offerings_by_course.get(code, [])
        if not valid_offs:
            missing_codes.append(code)
            continue

        chosen: Offering | None = None
        selected_id = candidate.selected_offerings.get(code)
        if selected_id:
            for off in valid_offs:
                if off.offering_id == selected_id:
                    chosen = off
                    break
        if chosen is None:
            valid_offs_sorted = sorted(valid_offs, key=lambda o: o.offering_id)
            chosen = valid_offs_sorted[0]

        verified_map[code] = chosen
        if chosen.is_simulated:
            any_simulated = True

    return verified_map, missing_codes, any_simulated


def _count_early_morning_periods(offerings: dict[str, Offering]) -> int:
    """统计已核实排课中落入早八节次（第 1-2 节）的总节数。"""
    early_set = set(EARLY_MORNING_PERIODS)
    count = 0
    for off in offerings.values():
        for slot in off.time_slots:
            for period in range(slot.start_period, slot.end_period + 1):
                if period in early_set:
                    count += 1
    return count


def _count_friday_afternoon_periods(offerings: dict[str, Offering]) -> int:
    """统计已核实排课中落入周五下午（第 5-10 节）的总节数。"""
    afternoon_set = set(FRIDAY_AFTERNOON_PERIODS)
    count = 0
    for off in offerings.values():
        for slot in off.time_slots:
            if slot.day_of_week != FRIDAY_DAY_OF_WEEK:
                continue
            for period in range(slot.start_period, slot.end_period + 1):
                if period in afternoon_set:
                    count += 1
    return count


def score_candidate(
    candidate: PlanCandidate,
    request: PlanRequest,
    context: CurriculumContext,
) -> SoftScoreResult:
    """计算单个候选方案的软约束得分，不修改传入参数。"""
    prefs = request.soft_preferences
    target_cid = request.curriculum.curriculum_id

    # item_scores 仅放实际可计算得分项；neutral_scored_items 放因缺少已核实时间按中性分计入的启用项
    item_scores: dict[str, float] = {}
    neutral_scored_items: dict[str, float] = {}
    active_weights: dict[str, float] = {}
    unknown_items: list[str] = []
    unmet_preferences: list[str] = []
    summary_parts: list[str] = []

    # 1. 学分接近目标（请求未给出目标学分时，该项未启用不计分）
    if prefs.target_credits is not None:
        credit_diff = abs(candidate.total_credits - prefs.target_credits)
        credit_score = max(0.0, round(100.0 - credit_diff * CREDIT_DIFF_PENALTY_PER_CREDIT, 2))
        item_scores["TARGET_CREDITS"] = credit_score
        active_weights["TARGET_CREDITS"] = SOFT_SCORE_WEIGHTS["TARGET_CREDITS"]
        if credit_diff > 0:
            unmet_preferences.append(
                f"总学分 {candidate.total_credits} 与目标学分 {prefs.target_credits} 相差 {round(credit_diff, 2)} 学分"
            )
            summary_parts.append(
                f"学分接近度 {credit_score} 分（与目标相差 {round(credit_diff, 2)} 学分）"
            )
        else:
            summary_parts.append(
                f"学分接近度 {credit_score} 分（正好达到目标学分 {prefs.target_credits}）"
            )

    # 2 & 3. 避开早八与周五下午空闲：依赖已核实上课时间
    verified_offerings, missing_time_codes, any_simulated = _resolve_verified_offerings(
        candidate,
        target_cid,
        context,
    )
    schedule_verified = len(candidate.course_codes) > 0 and len(missing_time_codes) == 0
    scored_with_schedule = False

    if not schedule_verified:
        unknown_items.extend(["AVOID_EARLY_MORNING", "FREE_FRIDAY_AFTERNOON"])
        enabled_unknown: list[str] = []
        if prefs.avoid_early_morning:
            neutral_scored_items["AVOID_EARLY_MORNING"] = NEUTRAL_UNKNOWN_SCORE
            active_weights["AVOID_EARLY_MORNING"] = SOFT_SCORE_WEIGHTS["AVOID_EARLY_MORNING"]
            enabled_unknown.append("AVOID_EARLY_MORNING")
        if prefs.prefer_free_friday:
            neutral_scored_items["FREE_FRIDAY_AFTERNOON"] = NEUTRAL_UNKNOWN_SCORE
            active_weights["FREE_FRIDAY_AFTERNOON"] = SOFT_SCORE_WEIGHTS["FREE_FRIDAY_AFTERNOON"]
            enabled_unknown.append("FREE_FRIDAY_AFTERNOON")

        if enabled_unknown:
            summary_parts.append(
                f"有 {len(enabled_unknown)} 项偏好（{', '.join(enabled_unknown)}）因缺少已核实的上课时间无法判断，"
                f"已按中性分 {NEUTRAL_UNKNOWN_SCORE} 计入（待核实）"
            )
        else:
            summary_parts.append("早八与周五下午偏好待核实（部分或全部课程缺少已核实上课时间）")
    else:
        if prefs.avoid_early_morning:
            early_periods = _count_early_morning_periods(verified_offerings)
            early_score = max(
                0.0,
                round(100.0 - early_periods * EARLY_MORNING_PENALTY_PER_PERIOD, 2),
            )
            item_scores["AVOID_EARLY_MORNING"] = early_score
            active_weights["AVOID_EARLY_MORNING"] = SOFT_SCORE_WEIGHTS["AVOID_EARLY_MORNING"]
            scored_with_schedule = True
            if early_periods > 0:
                unmet_preferences.append(f"包含 {early_periods} 节早八课程（第 1-2 节）")
                summary_parts.append(f"避开早八 {early_score} 分（含 {early_periods} 节早八）")
            else:
                summary_parts.append(f"避开早八 {early_score} 分（模拟/已核实课表未落入第 1-2 节）")

        if prefs.prefer_free_friday:
            friday_periods = _count_friday_afternoon_periods(verified_offerings)
            friday_score = max(
                0.0,
                round(100.0 - friday_periods * FRIDAY_AFTERNOON_PENALTY_PER_PERIOD, 2),
            )
            item_scores["FREE_FRIDAY_AFTERNOON"] = friday_score
            active_weights["FREE_FRIDAY_AFTERNOON"] = SOFT_SCORE_WEIGHTS["FREE_FRIDAY_AFTERNOON"]
            scored_with_schedule = True
            if friday_periods > 0:
                unmet_preferences.append(f"周五下午（第 5-10 节）包含 {friday_periods} 节课程")
                summary_parts.append(f"周五下午空闲 {friday_score} 分（含 {friday_periods} 节课程）")
            else:
                summary_parts.append(f"周五下午空闲 {friday_score} 分（周五下午第 5-10 节无排课）")

    # 按全部启用的评分项（实际得分项 + 中性分项）加权归一化计算总分
    combined_scores = {**item_scores, **neutral_scored_items}
    weight_sum = sum(active_weights.values())
    if weight_sum > 0:
        total_score = round(
            sum(combined_scores[k] * active_weights[k] for k in combined_scores) / weight_sum,
            2,
        )
    else:
        total_score = 0.0

    based_on_simulated = bool(scored_with_schedule and any_simulated)
    if based_on_simulated:
        summary_parts.append("注：时间偏好得分建立在模拟排课数据上")

    summary = "；".join(summary_parts) if summary_parts else "未启用可计分的软偏好项，总分为 0.0。"

    return SoftScoreResult(
        total_score=total_score,
        item_scores=item_scores,
        neutral_scored_items=neutral_scored_items,
        weights=active_weights,
        unknown_items=unknown_items,
        unmet_preferences=unmet_preferences,
        summary=summary,
        based_on_simulated_schedule=based_on_simulated,
    )
