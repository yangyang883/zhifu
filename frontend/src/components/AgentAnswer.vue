<script setup lang="ts">
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'
import Icon from './AppIcon.vue'
import type { ChatTurnResponse } from '../types/contracts'
import { splitAnswer,type TurnCards } from '../domain'

const props = defineProps<{ text: string; cards?:TurnCards; planning?: ChatTurnResponse["planning"] }>()
const markdown = new MarkdownIt({html: false, breaks: true}).disable('image')
const gapLabel={build:'补基础',extend:'拓展已有能力',explore:'探索方向'}
const fitLabel={ready:'可从已有基础衔接',prepare:'建议先做基础练习',unknown:'基础适配待了解'}
const viewTitles:Record<string,string>={replace:'调整后的课程',sequence:'建议学习顺序',lower:'职业关联相对较低的课程',
  compare:'课程比较',explain:'推荐依据',exclude:'排除后的清单',filter:'筛选结果',demote:'调整后的优先级',difference:'本版清单'}
const recommendationTitle=computed(()=>{
  const result=props.cards?.recommend_courses
  if(!result)return '相关课程'
  if(result.sequence_conflict)return '顺序待核实'
  return viewTitles[result.operation || ''] || '按推荐优先级排列'
})
type CourseRow={title:string;code:string;credits:number|null;category:string;reason:string;caution:string;prerequisite:string;reference:string;skill:string;details?:string}
const blankCourse=(title:string,details=''):CourseRow=>({title,code:'',credits:null,category:'',reason:'',caution:'',prerequisite:'',reference:'',skill:'',details})
const answer = computed<{body:string;tools:string[]|undefined;calculation:string;sources:string[];planCourses:{title:string;details:string}[];courses:CourseRow[]}>(() => {
  const c=props.cards
  if(!c){const s=splitAnswer(props.text);return {...s,courses:s.courses.map(r=>blankCourse(r.title,r.details))}}
  return {
    body:c.answer,tools:c.tools,calculation:'',sources:c.sources.map(s=>'['+s.id+'] '+s.file+' · 第 '+s.page+' 页'),
    planCourses:(c.planCourses||[]).map(r=>({title:r.name+'（'+r.code+'）',details:r.credits==null?'':r.credits+' 学分'})),
    courses:(c.recommend_courses?.recommendations||[]).map(r=>({
      title:r.course.name,
      code:r.course.code,
      credits:r.course.credits,
      category:r.course.category || '',
      reason:r.reason || '',
      caution:r.caution || '',
      prerequisite:r.prerequisite_status==='UNKNOWN'?'官方先修待核实':'',
      reference:r.course.reference?(String(r.course.reference).split(':').pop()||''):'',
      skill:r.skill || ''
    }))
  }
})
const body = computed(() => markdown.render(answer.value.body.replace(/\r\n?/g, '\n')
  .replace(/^(?:[ \t]*\|[- :|]+\|[ \t]*)$/gm, line=>line.trim())))
const candidates = computed(() => props.planning?.plan_candidates ?? [])
const shared = computed(() => candidates.value.length < 2 ? [] :
  candidates.value[0]!.course_codes.filter(code => candidates.value.every(row => row.course_codes.includes(code))))
const ESTIMATE_PREFIX = '仅按已录入记录估算，实际缺口可能更小或为零。'
const auditBasis = computed(() => {
  const issues = props.cards?.credit_audit?.rule_issues ?? []
  let estimated = false
  const seen = new Set<string>()
  const items: { key: string; text: string; courses: string[] }[] = []
  for (const r of issues) {
    if (r.rule_id === 'audit-gap-personal-review') continue
    if (r.message.includes(ESTIMATE_PREFIX) || r.unknown_reason === 'INCOMPLETE_RECORDS') {
      estimated = true
    }
    const clean = r.message.split(ESTIMATE_PREFIX).join('').trim()
    if (!clean || seen.has(clean)) continue
    seen.add(clean)
    items.push({ key: r.rule_id || clean, text: clean, courses: r.course_codes || [] })
  }
  return { estimated, items }
})
const creditProgress = computed(() => props.cards?.credit_audit?.progress ?? null)
const mainCreditModules = computed(() => (creditProgress.value?.modules ?? []).filter(m => !m.nested))
const nestedCreditModules = computed(() => (creditProgress.value?.modules ?? []).filter(m => m.nested))
function progressStatusLabel(status: string) {
  if (status === 'met') return '已达标'
  if (status === 'estimate') return '估算缺口'
  if (status === 'gap') return '有缺口'
  return '待核实'
}
function courseLabel(code: string) {
  const row = answer.value.planCourses.find(item => item.title.endsWith('（' + code + '）'))
  return row ? [row.title, row.details].filter(Boolean).join(' · ') : code
}
</script>

<template>
  <section v-if="cards?.saved_pathway" class="answer-courses" aria-label="已保存的个人路线">
    <h4>{{cards.saved_pathway.goal}} · 已保存版本 {{cards.saved_pathway.version}}</h4>
    <p v-for="(stage,i) in cards.saved_pathway.stages" :key="i">
      <strong>阶段 {{i+1}} · {{stage.completed?'你已标记完成':'未标记完成'}}</strong><br>{{stage.text}}
    </p>
    <small>这是你保存的个人建议和自报进度，课程要求以学校公布为准。</small>
  </section>
  <details v-if="cards?.memoryChanges?.length" class="request-info">
    <summary>个人记忆已更新</summary>
    <small>本轮涉及 {{cards.memoryChanges.length}} 项，可在学业档案中查看和管理。</small>
  </details>
  <div class="markdown-answer" v-html="body"></div>
  <section v-if="answer.courses.length" aria-label="相关课程" class="course-recommendations">
    <h4 class="rec-heading">{{recommendationTitle}}<span>共 {{answer.courses.length}} 门 · 按推荐优先级</span></h4>
    <article v-for="(course, index) in answer.courses" :key="index" class="rec-card">
      <div class="rec-card-head">
        <span class="rec-index">{{String(index+1).padStart(2,'0')}}</span>
        <div class="rec-title"><strong>{{course.title}}</strong><span class="rec-meta">{{course.code}}<template v-if="course.credits!=null"> · {{course.credits}} 学分</template><template v-if="course.category"> · {{course.category}}</template></span></div>
      </div>
      <div class="rec-body">
        <div class="rec-row"><span class="rec-label">推荐理由</span><p>{{course.reason}}</p></div>
        <div class="rec-row" v-if="course.skill"><span class="rec-label">关联能力</span><p class="rec-tags"><span class="skill-tag">{{course.skill}}</span></p></div>
        <div class="rec-row" v-if="course.prerequisite || course.caution"><span class="rec-label">修读提醒</span><p class="rec-caution"><Icon name="CircleAlert" :size="14"/>{{course.prerequisite || course.caution}}</p></div>
      </div>
    </article>
  </section>
  <small v-if="cards?.recommend_courses?.recommendations.length">{{cards.recommend_courses.limitations}}</small>
  <details v-if="cards?.recommend_courses?.coverage_info" class="request-info">
    <summary>目录范围与匹配依据</summary>
    <p>{{cards.recommend_courses.coverage_info.status}}</p>
    <p>专业目录 {{cards.recommend_courses.coverage_info.imported}} 门，含同届通识和通修的核验范围共 {{cards.recommend_courses.coverage_info.verified}} 门。实际选课资格需另核实。</p>
    <p v-for="r in cards.recommend_courses.recommendations" :key="r.course.code">
      {{r.course.name}} · {{r.skill || '能力关联待核实'}}
      <template v-if="r.career_score!=null"> · 目标相关分 {{r.career_score}} / 30 · 综合排序分 {{r.score}}</template>
    </p>
    <small>分数用于本次相对比较，不代表成绩、课程质量或修读资格。</small>
  </details>
  <section v-if="cards?.academic_pathway" class="answer-courses" aria-label="学习路线">
    <h4>{{cards.academic_pathway.goal}}</h4>
    <p>{{cards.academic_pathway.current_stage}} · {{cards.academic_pathway.gaps.join('、')}}</p>
    <div class="academic-timeline">
    <article v-for="(s,i) in cards.academic_pathway.stages" :key="i" class="evidence-item">
      <strong>阶段 {{i+1}} · {{s.title}} <span class="stage-semester">{{s.semester}}</span></strong><p>{{s.objective}}</p>
      <p v-for="c in s.courses" :key="c.code">{{c.name}}（{{c.code}}） {{c.credits==null?'学分待核实':c.credits+' 学分'}}</p>
      <p v-for="d in s.deferred" :key="d.course.code">暂缓 {{d.course.name}}，先核对 {{d.needed.join('、')}}</p>
      <p>技能 · {{s.skills.join('、')}}</p><p>实践 · {{s.practice}}</p>
    </article>
    </div>
    <small>{{cards.academic_pathway.advisory_risks.join('。')}} {{cards.academic_pathway.limitations}}</small>
  </section>
  <section v-if="cards?.academic_risk" aria-label="风险自查">
    <p v-if="cards.academic_risk.record_status==='MISSING'">尚未提供修读记录，实际进度未知。</p>
    <p v-if="cards.academic_risk.summary">核对 {{cards.academic_risk.summary.checked_rules}} 项，已满足 {{cards.academic_risk.summary.satisfied}} 项，缺口 {{cards.academic_risk.summary.shortfall}} 项，待核实 {{cards.academic_risk.summary.insufficient_evidence}} 项。</p>
    <details><summary>查看逐项风险和依据</summary>
    <p v-for="r in cards.academic_risk.rules" :key="r.rule_id">{{r.assessment==='PASS'?'已满足':r.assessment==='FAIL'?'有缺口':'待核实'}} · {{r.message}}</p>
    </details><small>{{cards.academic_risk.limitations}}</small>
  </section>
  <section v-if="creditProgress && mainCreditModules.length" class="credit-audit-card" aria-label="学分审核进度">
    <div class="credit-audit-head">
      <strong>培养方案学分进度</strong>
      <span class="credit-audit-badge">{{creditProgress.completeness==='DECLARED_COMPLETE' || creditProgress.completeness==='VERIFIED_COMPLETE' ? '按已确认记录' : '按已录入记录估算'}}</span>
    </div>
    <p class="credit-audit-totals">
      课程学分已修 <strong>{{creditProgress.earned}}</strong>
      <template v-if="creditProgress.course_required!=null"> / 要求 {{creditProgress.course_required}} 学分（差额 {{creditProgress.remaining ?? 0}} 学分）</template>
      <template v-if="creditProgress.in_progress"> · 在修 {{creditProgress.in_progress}} 学分</template>
    </p>
    <table class="credit-audit-table">
      <thead>
        <tr><th>课程模块</th><th>要求</th><th>已修</th><th>在修</th><th>缺口</th><th>状态</th></tr>
      </thead>
      <tbody>
        <tr v-for="m in mainCreditModules" :key="m.name">
          <td>{{m.name}}</td>
          <td>{{m.required ?? '待核实'}}</td>
          <td>{{m.earned}}</td>
          <td>{{m.in_progress}}</td>
          <td>{{m.remaining ?? '待核实'}}</td>
          <td><span class="audit-status-chip" :class="'st-'+m.status">{{progressStatusLabel(m.status)}}</span></td>
        </tr>
      </tbody>
    </table>
    <details v-if="nestedCreditModules.length" class="credit-submodules">
      <summary>查看细分模块进度（{{nestedCreditModules.length}} 项）</summary>
      <table class="credit-audit-table compact">
        <thead>
          <tr><th>细分模块</th><th>所属大类</th><th>要求</th><th>已修</th><th>缺口</th></tr>
        </thead>
        <tbody>
          <tr v-for="m in nestedCreditModules" :key="m.category + ':' + m.name">
            <td>{{m.name}}</td>
            <td>{{m.category}}</td>
            <td>{{m.required ?? '待核实'}}</td>
            <td>{{m.earned}}</td>
            <td>{{m.remaining ?? '待核实'}}</td>
          </tr>
        </tbody>
      </table>
    </details>
    <p v-if="creditProgress.practice_required!=null || creditProgress.graduation_required!=null" class="credit-audit-unknown">
      <template v-if="creditProgress.practice_required!=null">实践教学要求 {{creditProgress.practice_required}} 学分（未录入，待核实）</template>
      <template v-if="creditProgress.practice_required!=null && creditProgress.graduation_required!=null">；</template>
      <template v-if="creditProgress.graduation_required!=null">毕业最低总学分 {{creditProgress.graduation_required}} 学分（需结合实践学分核对）</template>
    </p>
  </section>
  <details v-if="auditBasis.items.length"><summary>查看自查依据</summary>
    <p v-if="auditBasis.estimated" class="audit-estimate-note">注：仅按已录入记录估算，实际缺口可能更小或为零。</p>
    <div v-for="item in auditBasis.items" :key="item.key" class="audit-basis-row">
      <p>{{item.text}}</p>
      <small v-if="item.courses.length" class="audit-basis-courses">计入课程：{{item.courses.map(courseLabel).join('、')}}</small>
    </div>
  </details>
  <section v-if="planning" class="answer-courses" aria-label="课程修读结果">
    <h4>{{planning.is_simulated ? '情景模拟 · 只读' : '学期课程修读建议'}}</h4>
    <p v-if="planning.is_simulated && planning.scenario_diff">{{planning.scenario_diff.summary}}</p>
    <p v-if="shared.length">共同课程</p>
    <ul v-if="shared.length"><li v-for="code in shared" :key="code">{{courseLabel(code)}}</li></ul>
    <article v-for="(candidate, index) in candidates" :key="candidate.candidate_id" class="evidence-item">
      <strong>方案 {{index + 1}} · {{candidate.total_credits}} 学分</strong>
      <ul><li v-for="code in candidate.course_codes.filter(code => !shared.includes(code))" :key="code">{{courseLabel(code)}}</li></ul>
      <template v-for="detail in cards?.basis?.candidates?.filter(d=>d.id===candidate.candidate_id)" :key="detail.id">
        <p v-if="cards?.goal_courses?.length">目标相关课程 · {{detail.goal_hits.map(courseLabel).join('、') || '本方案未包含匹配课程'}}</p>
        <p v-if="detail.gap_hits?.length">可补充自查中待修类别的课程 · {{detail.gap_hits.map(courseLabel).join('、')}}。仍需核对实际认定。</p>
        <p v-if="detail.distance!=null">{{detail.distance===0?'符合学分软目标':(detail.distance>0?'高于':'低于')+'软目标 '+Math.abs(detail.distance)+' 学分'}}。{{detail.unknown}} 项条件待核实。</p>
        <small v-if="detail.unmet.length">{{detail.unmet.join('；')}}</small>
      </template>
      <p v-if="!candidate.valid">这个组合存在未满足的条件。</p>
    </article>
    <p v-if="!candidates.length">当前条件下没有可展示的课程组合。</p>
    <p v-if="candidates.some(candidate => candidate.has_unknown)">部分条件尚待核实，请在选课前确认先修和实际开课安排。</p>
    <p v-if="planning.truncated">以上是已找到的组合，仍可能有其他可行方案。</p>
  </section>
  <details v-if="answer.calculation || cards?.basis || cards?.credit_audit" class="request-info">
    <summary>查看计算依据</summary>
    <template v-if="cards?.basis">
      <p v-if="cards.basis.target">学分软目标 {{cards.basis.target}} 学分 {{cards.basis.source==='automatic_memory'?'（来自自动记忆）':''}}</p>
      <p v-if="cards.basis.bounds.min_credits!=null">最低 {{cards.basis.bounds.min_credits}} 学分</p>
      <p v-if="cards.basis.bounds.max_credits!=null">最高 {{cards.basis.bounds.max_credits}} 学分</p>
      <p v-if="cards.goal_courses?.length">排序参考 {{cards.goal_courses.join('、')}}。硬条件优先，部分课程可能未入选。</p>
      <p v-if="cards.basis.personal_gaps.length">个人自查中有 {{cards.basis.personal_gaps.length}} 项缺口，完整性请查看诊断。</p>
    </template>
    <div v-if="answer.calculation" class="calculation-text">{{answer.calculation}}</div>

  </details>
  <details v-if="answer.sources.length" class="request-info">
    <summary>展开官方来源（{{answer.sources.length}}）</summary>
    <ul><li v-for="source in answer.sources" :key="source">{{source}}</li></ul>
  </details>
</template>

<style scoped>
.calculation-text { white-space: pre-wrap; overflow-wrap: anywhere; margin-top: .75rem; }
.audit-estimate-note { font-size: 12.5px; color: #647c87; margin: 6px 0 8px; }
.audit-basis-row { margin: 6px 0; }
.audit-basis-row p { margin: 0; }
.audit-basis-courses { display: block; margin-top: 2px; font-size: 12px; color: #5b7480; }
.credit-audit-card { margin: 12px 0; padding: 14px 16px; border: 1px solid #d9e8ec; border-radius: 12px; background: #f8fcfd; }
.credit-audit-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
.credit-audit-head strong { font-size: 14.5px; color: #1f3844; }
.credit-audit-badge { font-size: 12px; padding: 2px 8px; border-radius: 999px; background: #e6f4f7; color: #007791; }
.credit-audit-totals { margin: 0 0 10px; font-size: 13.5px; color: #3b5560; }
.credit-audit-table { width: 100%; border-collapse: collapse; font-size: 13px; background: #fff; border-radius: 8px; overflow: hidden; }
.credit-audit-table th, .credit-audit-table td { padding: 7px 9px; border: 1px solid #e1ecef; text-align: left; }
.credit-audit-table th { background: #f2f8fa; color: #4d6773; font-weight: 600; }
.credit-audit-table.compact th, .credit-audit-table.compact td { padding: 5px 8px; font-size: 12.5px; }
.audit-status-chip { display: inline-block; font-size: 11.5px; padding: 1px 7px; border-radius: 999px; }
.audit-status-chip.st-met { background: #e6f6ee; color: #197149; }
.audit-status-chip.st-estimate { background: #fbf4e2; color: #8a681e; }
.audit-status-chip.st-gap { background: #fcecec; color: #b24a4a; }
.audit-status-chip.st-unknown { background: #edf3f5; color: #556d78; }
.credit-submodules { margin-top: 8px; font-size: 12.5px; color: #526b77; }
.credit-submodules summary { cursor: pointer; color: #007e98; margin-bottom: 6px; }
.credit-audit-unknown { margin: 8px 0 0; font-size: 12px; color: #7a8f99; line-height: 1.5; }
.markdown-answer :deep(table) { border-collapse: collapse; max-width: 100%; overflow-x: auto; }
.markdown-answer :deep(:is(th,td)) { min-width: 5em; padding: .35em .55em; border: 1px solid #d6e1e6; vertical-align: top; }
</style>
