"""智辅（PathPilot）软约束评分模块（D5；ISSUE-02 修正缺失时间中性分；补齐课程组偏好计分）。"""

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

# 四项软约束默认等权配置（按全部启用评分项的权重归一化计算总分，范围 0-100）
SOFT_SCORE_WEIGHTS: dict[str, float] = {
    "TARGET_CREDITS": 1.0,
    "AVOID_EARLY_MORNING": 1.0,
    "FREE_FRIDAY_AFTERNOON": 1.0,
    "PREFERRED_COURSE_GROUPS": 1.0,
}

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

    item_scores: dict[str, float] = {}
    neutral_scored_items: dict[str, float] = {}
    active_weights: dict[str, float] = {}
    unknown_items: list[str] = []
    unmet_preferences: list[str] = []
    summary_parts: list[str] = []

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

    verified_offerings, missing_time_codes, any_simulated = _resolve_verified_offerings(
        candidate,
        target_cid,
        context,
    )
    schedule_verified = len(candidate.course_codes) > 0 and len(missing_time_codes) == 0
    scored_with_schedule = False

    if not schedule_verified:
        # NEW-01：仅当学生启用了某项时间偏好且缺少已核实上课时间时，才记入 unknown_items 并按中性分计入
        enabled_unknown: list[str] = []
        if prefs.avoid_early_morning:
            unknown_items.append("AVOID_EARLY_MORNING")
            neutral_scored_items["AVOID_EARLY_MORNING"] = NEUTRAL_UNKNOWN_SCORE
            active_weights["AVOID_EARLY_MORNING"] = SOFT_SCORE_WEIGHTS["AVOID_EARLY_MORNING"]
            enabled_unknown.append("AVOID_EARLY_MORNING")
        if prefs.prefer_free_friday:
            unknown_items.append("FREE_FRIDAY_AFTERNOON")
            neutral_scored_items["FREE_FRIDAY_AFTERNOON"] = NEUTRAL_UNKNOWN_SCORE
            active_weights["FREE_FRIDAY_AFTERNOON"] = SOFT_SCORE_WEIGHTS["FREE_FRIDAY_AFTERNOON"]
            enabled_unknown.append("FREE_FRIDAY_AFTERNOON")

        if enabled_unknown:
            summary_parts.append(
                f"有 {len(enabled_unknown)} 项偏好（{', '.join(enabled_unknown)}）因缺少已核实的上课时间无法判断，"
                f"已按中性分 {NEUTRAL_UNKNOWN_SCORE} 计入（待核实）"
            )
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

    # 课程组偏好：按候选中属于偏好课程组的课程占比计分（全属于=100，全不属于=0）。
    # 与时间偏好同一保守口径：目录缺课或分组证据未核实（非 VERIFIED）时整项按中性分待核验，
    # 不让缺数据候选靠脑补的分组反超已核实方案。
    group_on_simulated = False
    if prefs.preferred_course_groups:
        preferred_groups = set(prefs.preferred_course_groups)
        catalog_by_code = {
            course.course_code: course
            for course in context.courses
            if course.curriculum_id == target_cid
        }
        candidate_courses = [catalog_by_code.get(code) for code in candidate.course_codes]
        groups_verified = len(candidate.course_codes) > 0 and all(
            course is not None and course.evidence_state == "VERIFIED"
            for course in candidate_courses
        )
        if not groups_verified:
            unknown_items.append("PREFERRED_COURSE_GROUPS")
            neutral_scored_items["PREFERRED_COURSE_GROUPS"] = NEUTRAL_UNKNOWN_SCORE
            active_weights["PREFERRED_COURSE_GROUPS"] = SOFT_SCORE_WEIGHTS["PREFERRED_COURSE_GROUPS"]
            summary_parts.append(
                f"课程组偏好（PREFERRED_COURSE_GROUPS）因目录缺课或分组证据未核实无法判断，"
                f"已按中性分 {NEUTRAL_UNKNOWN_SCORE} 计入（待核实）"
            )
        else:
            hit_count = sum(
                1 for course in candidate_courses if course.course_group in preferred_groups
            )
            total_count = len(candidate_courses)
            group_score = round(100.0 * hit_count / total_count, 2)
            item_scores["PREFERRED_COURSE_GROUPS"] = group_score
            active_weights["PREFERRED_COURSE_GROUPS"] = SOFT_SCORE_WEIGHTS["PREFERRED_COURSE_GROUPS"]
            group_on_simulated = context.is_simulated or any(
                course.is_simulated for course in candidate_courses
            )
            if hit_count < total_count:
                unmet_preferences.append(
                    f"{total_count - hit_count}/{total_count} 门课程不属于偏好课程组"
                    f"（{'、'.join(prefs.preferred_course_groups)}）"
                )
            summary_parts.append(
                f"课程组偏好 {group_score} 分（{hit_count}/{total_count} 门属于偏好课程组）"
            )

    combined_scores = {**item_scores, **neutral_scored_items}
    weight_sum = sum(active_weights.values())
    if weight_sum > 0:
        total_score = round(
            sum(combined_scores[k] * active_weights[k] for k in combined_scores) / weight_sum,
            2,
        )
    else:
        total_score = 0.0

    based_on_simulated = bool(scored_with_schedule and any_simulated) or group_on_simulated
    if scored_with_schedule and any_simulated:
        summary_parts.append("注：时间偏好得分建立在模拟排课数据上")
    if group_on_simulated:
        summary_parts.append("注：课程组偏好得分建立在模拟课程目录数据上")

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
