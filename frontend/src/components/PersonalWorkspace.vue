<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { getPersonalWorkspace, editPersonalWorkspace, type PersonalWorkspace, type PersonalStatus, type PersonalDraft } from '../api/client'
import { memoryContentLabel, sameCurriculum, splitAnswer } from '../domain'
import type { CurriculumKey } from '../types/contracts'

const props = defineProps<{ tab:'profile'|'diagnosis'|'history'|'pathway'; curriculum:CurriculumKey|null;
  suggestion?:import('../domain').RouteSuggestion;answer?:string; sessionId?:string; candidateId?:string }>()
const emit = defineEmits<{ changed:[]; continueDraft:[codes:string[]] }>()
const data=ref<PersonalWorkspace|null>(null), busy=ref(false), error=ref(''), notice=ref('')
const grade=ref<number|''>('')
const code=ref(''), status=ref<PersonalStatus>('PASSED')
const studyNote=ref('')
const goal=ref(''), strengths=ref(''), difficulties=ref('')
const summaryDraft=computed(()=>{
  if(!data.value)return ''
  const workspace=data.value
  const lines:string[]=[]
  if(goal.value.trim())lines.push('当前目标是'+goal.value.trim())
  if(strengths.value.trim())lines.push('已有基础是'+strengths.value.trim())
  if(difficulties.value.trim())lines.push('想重点解决'+difficulties.value.trim())
  for(const [key,label] of Object.entries(statusText)){
    const records=workspace.records.filter(r=>r.status===key)
    if(!records.length)continue
    const names=records.slice(0,4).map(r=>r.name || r.code).join('、')
    lines.push('档案记录'+label+'的课程有'+names+(records.length>4?'等 '+records.length+' 门':''))
  }
  const route=workspace.pathways[0]
  if(route){
    const next=route.stages.find(s=>!s.completed)
    lines.push('路线「'+route.goal+'」中，已自行标记完成 '+route.stages.filter(s=>s.completed).length+' 个阶段')
    if(next)lines.push('下次想继续讨论'+next.text)
  }
  return lines.map(line=>line.length>100?line.slice(0,99)+'…':line).join('。\n').slice(0,800)
})
const previousNote=ref<string|null>(null)
function adoptSummary(){
  previousNote.value=studyNote.value
  studyNote.value=summaryDraft.value
  notice.value='草稿已放入编辑框。检查内容后，点击保存个人资料。'
}
const routeGoal=ref(''), routeStages=ref('')
const excerpts=computed(()=>{
  if(props.suggestion)return []
  const {body,sources}=splitAnswer(props.answer || '')
  const readable=body.replace(/\[(\d+)\](?!\()/g, (_marker,id:string)=>{
    const source=sources.find(value=>value.startsWith('['+id+'] '))
    return source ? '（'+source.slice(id.length+3)+'）' : ''
  })
  return Array.from(new Set(readable.split(/\r?\n/).map(line=>line.trim()).filter(Boolean)))
})
function addExcerpt(line:string){
  const stages=routeStages.value.split('\n').map(s=>s.trim()).filter(Boolean)
  if(!stages.includes(line)) stages.push(line)
  routeStages.value=stages.join('\n')
}
function saveRoute(){
  return operate(async()=>{
    const stages=routeStages.value.split('\n').map(s=>s.trim()).filter(Boolean)
    if(stages.length>12 || stages.some(s=>s.length>1000)) throw new Error('路线最多包含 12 个阶段，每个阶段最多 1000 字。')
    await edit('/pathways','POST',{goal:routeGoal.value, stages})
    notice.value='个人路线已保存。'
  })
}
const title=ref('下学期修读建议'), draft=ref<PersonalDraft|null>(null)
const statusText={PASSED:'已通过',FAILED:'未通过',IN_PROGRESS:'在修'}
const ruleText={PASS:'已满足',FAIL:'尚未满足',UNKNOWN:'无法核验'}

async function loadWorkspace() {
  const result=await getPersonalWorkspace()
  if (!sameCurriculum(result.curriculum, props.curriculum)) throw new Error('培养方案已变化，请重新打开。')
  data.value=result
  return result
}
async function operate(operation:()=>Promise<void>) {
  if(busy.value)return
  busy.value=true;error.value='';notice.value=''
  try{await operation()}catch(e){error.value=e instanceof Error?e.message:'请求未完成'}
  finally{busy.value=false}
}
function initialize() {
  return operate(async()=>{
    const result=await loadWorkspace()
    routeGoal.value=result.pathways?.[0]?.goal || result.profile.goal || ''
    routeStages.value=result.pathways?.[0]?.stages.map(s=>s.text).join('\n') || ''
    if(props.suggestion){
      const path=props.suggestion
      routeGoal.value=path.goal
      routeStages.value=path.stages.map((s,i)=>[
        s.semester,s.title,s.objective,
        s.courses.length?'建议课程 '+s.courses.map(c=>c.name+'（'+c.code+'）').join('、'):'',
        '练习技能 '+s.skills.join('、'),'实践 '+s.practice,
        ...s.deferred.map(d=>d.course.name+' 暂缓，先核对 '+d.needed.join('、')),
        i===0?[path.current_stage,...path.gaps,...path.advisory_risks,path.limitations].join(' · '):''
      ].filter(Boolean).join(' ｜ ')).join('\n')
    }
    studyNote.value=result.profile.study_note || ''
    goal.value=result.profile.goal || ''
    strengths.value=result.profile.strengths || ''
    difficulties.value=result.profile.difficulties || ''
  })
}
async function edit(route:string, method:'PUT'|'POST'|'DELETE', values:Record<string,unknown>) {
  if(!data.value)return
  const result=await editPersonalWorkspace(route,method,{...values,state_version:data.value.state_version})
  if (!sameCurriculum(result.curriculum, props.curriculum)) throw new Error('培养方案已变化，请重新打开。')
  if (result.state_version !== data.value.state_version) emit('changed')
  data.value=result
}
const labels:Record<string,string>={goal:'发展目标',strengths:'能力',difficulties:'学习困难',interest:'兴趣',method:'学习方法',category:'课程偏好',credits:'每学期学分偏好'}
function declareRecords(status:string){
  return operate(()=>edit('/completeness','PUT',{curriculum:data.value!.curriculum,status}))
}
function memoryEdit(kind?:string,value=''){
  return operate(async()=>{
    const m=data.value?.memory
    await edit('/memory','PUT',{curriculum:data.value!.curriculum,revision:m?.revision||0,enabled:kind?true:!m?.enabled,kind,value})
    notice.value='自动记忆设置已更新'
  })
}
function saveRecord(){
  return operate(async()=>{
    await edit('/records/'+encodeURIComponent(code.value.trim()), 'PUT',{status:status.value,grade:status.value==='IN_PROGRESS' || grade.value===''?null:grade.value})
    grade.value='';code.value='';notice.value='自报修读记录已保存。'
  })
}
function removeRecord(value:string){
  return operate(async()=>{await edit('/records/'+encodeURIComponent(value),'DELETE',{});notice.value='自报记录已删除。'})
}
function saveProfile(){
  return operate(async()=>{
    await edit('/profile','PUT',{goal:goal.value,strengths:strengths.value,difficulties:difficulties.value,study_note:studyNote.value})
    previousNote.value=null
    notice.value='个人目标及能力自述已保存。'
  })
}
function saveDraft(){
  return operate(async()=>{
    await edit('/drafts','POST',{session_id:props.sessionId,candidate_id:props.candidateId,title:title.value,
      draft_id:draft.value?.draft_id,draft_version:draft.value?.version})
    draft.value=null;notice.value='参考草稿已保存。'
  })
}
function newest(item:PersonalDraft) {
  return Math.max(item.version,...(data.value?.drafts.filter(d=>d.draft_id===item.draft_id).map(d=>d.version) || []))
}
function restoreDraft(item:PersonalDraft){
  return operate(async()=>{
    await edit('/drafts/'+encodeURIComponent(item.draft_id)+'/restore','POST',{
      source_version:item.version,draft_version:newest(item),
    })
    notice.value='已恢复为新的参考草稿版本。'
  })
}
function download(item:PersonalDraft){
  const text=['个人修读参考建议','学分,'+item.candidate.total_credits,'课程代码',...item.candidate.course_codes].join('\n')
  const url=URL.createObjectURL(new Blob(['\uFEFF'+text],{type:'text/csv;charset=utf-8'}))
  const link=document.createElement('a')
  link.href=url;link.download='pathpilot-reference-plan.csv';link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
onMounted(initialize)
</script>

<template>
  <p v-if="error" role="alert">{{error}} <button class="text-button" @click="initialize">重新读取</button></p>
  <p v-if="notice" role="status">{{notice}}</p>
  <p v-if="busy && !data" role="status">正在读取个人工作区…</p>
  <template v-if="data">
    <p class="dialog-intro">{{data.curriculum.cohort}}级 · {{data.major_name || data.curriculum.major_code}}<template v-if="data.curriculum.program_track!=='none' && !data.major_name?.includes(data.curriculum.program_track)"> · {{data.curriculum.program_track}}</template> · {{data.catalog.activated?'已载入课程目录':'课程目录待核验'}}</p>
    <template v-if="tab==='pathway'">
      <p v-if="suggestion">已按建议填入全部阶段。可编辑后保存，学习进度由你标记。</p>
      <details v-if="excerpts.length">
        <summary>从本轮回答选取阶段或实践建议</summary>
        <p>点击需要的内容加入下方草稿，编辑后保存。</p>
        <button v-for="line in excerpts" :key="line" type="button" class="history-option" @click="addExcerpt(line)">{{line}}</button>
      </details>
      <form class="course-form route-fields" @submit.prevent="saveRoute">
        <label>发展目标<input v-model="routeGoal" maxlength="1000" required/></label>
        <label>阶段目标或实践任务，每行一项<textarea v-model="routeStages" rows="5" required/></label>
        <button class="small-button primary" :disabled="busy">保存为个人路线新版本</button>
      </form>
      <section v-for="(route,i) in data.pathways" :key="route.version">
        <h3>版本 {{route.version}} · {{route.goal}}</h3>
        <button v-if="i>0" type="button" class="text-button" :disabled="busy"
          @click="routeGoal=route.goal;routeStages=route.stages.map(s=>s.text).join('\n')">载入此版本编辑（不直接保存）</button>
        <div v-for="(stage,j) in route.stages" :key="stage.text">
          {{stage.text}} · {{stage.completed?'本人已标记完成':'尚未标记完成'}}
          <button v-if="i===0" class="text-button" :disabled="busy" @click="operate(()=>edit('/pathways/progress/'+j,'PUT',{version:route.version,completed:!stage.completed}))">{{stage.completed?'撤销完成':'标记完成'}}</button>
        </div>
      </section>
    </template>
    <template v-else-if="tab==='profile'">
      <p class="field-note">目录{{data.catalog.activated ? '已激活' : '未激活'}} · {{data.catalog.coverage==='VERIFIED'?'已核验':data.catalog.coverage==='PARTIAL'?'部分核验':'待核验'}}</p>
      <p v-if="data.catalog.file" class="field-note">目录来源 {{data.catalog.file}}</p>
      <p class="field-note">当前为隔离开发身份。个人录入用于自查与推荐，学分取自当前培养方案目录。</p>
      <form class="course-form record-fields" @submit.prevent="saveRecord">
        <label>课程代码<input v-model="code" list="profile-courses" maxlength="60" required placeholder="按名称或代码搜索"/></label>
        <datalist id="profile-courses"><option v-for="c in data.course_options" :key="c.code" :value="c.code">{{c.name}}</option></datalist>
        <label>修读状态<select aria-label="修读状态" v-model="status"><option value="PASSED">已通过</option><option value="FAILED">未通过</option><option value="IN_PROGRESS">在修</option></select></label>
        <label>自报成绩（选填）<input type="number" min="0" max="100" step="any" v-model="grade" :disabled="status==='IN_PROGRESS'" placeholder="百分制"/></label>
        <button class="small-button primary" :disabled="busy">保存自报记录</button>
      </form>
      <p v-if="!data.records.length" class="field-note">尚无修读记录。</p>
      <div v-for="record in data.records" :key="record.code" class="history-option">
        <span>{{record.name || record.code}} · {{record.code}} · {{statusText[record.status]}}{{record.grade!=null?" · "+record.grade+" 分":""}} · {{record.credits ?? '未知'}} 学分 · {{record.source_type==='VERIFIED'?'已核验':'个人自报'}}</span>
        <span v-if="record.source_type==='USER_DECLARED'">
          <button class="text-button" :disabled="busy" @click="code=record.code;status=record.status;grade=record.grade??''">修改</button>
          <button class="text-button" :disabled="busy" @click="removeRecord(record.code)">删除 {{record.code}}</button>
        </span>
      </div>
      <section v-if="data.diagnosis.record_status && data.diagnosis.record_status!=='VERIFIED_COMPLETE'">
        <p>修读记录完整性 · {{data.diagnosis.record_status==='NO_PASSES'?'自报尚未通过任何课程':data.diagnosis.record_status==='DECLARED_COMPLETE'?'自报已录全':data.records.length?'暂按部分记录自查':'尚未提供记录'}}</p>
        <button v-if="data.records.length && data.diagnosis.record_status==='PARTIAL'" :disabled="busy" @click="declareRecords('DECLARED_COMPLETE')">我已录全修读记录</button>
        <button v-if="!data.records.some(r=>r.status==='PASSED') && data.diagnosis.record_status!=='NO_PASSES'" :disabled="busy" @click="declareRecords('NO_PASSES')">我确认尚未通过任何课程</button>
        <button v-if="['DECLARED_COMPLETE','NO_PASSES'].includes(data.diagnosis.record_status)" :disabled="busy" @click="declareRecords('RESET')">撤回声明</button>
      </section>
      <section class="profile-fields">
        <h3>自动学业记忆</h3>
        <p>开启后，从聊天中保存你自述的长期目标、学习基础和偏好，供本方案后续咨询使用。关闭会暂停记录和使用，不删除原有数据。手动档案和已授权偏好单独管理。</p>
        <button class="small-button" :disabled="busy" @click="memoryEdit()">{{data.memory?.enabled?'关闭自动记忆':'开启自动记忆'}}</button>
        <div v-if="data.memory?.enabled" v-for="item in data.memory.items" :key="item.kind">
          <label>{{labels[item.kind]}}<input v-model="item.value" maxlength="72"/></label>
          <button :disabled="busy||!item.value" @click="memoryEdit(item.kind,item.value)">更新</button>
          <button :disabled="busy" @click="memoryEdit(item.kind)">删除</button>
        </div>
      </section>
      <form class="course-form profile-fields" @submit.prevent="saveProfile">
        <label>发展目标<input v-model="goal" maxlength="240"/></label>
        <label>能力自述<input v-model="strengths" maxlength="240"/></label>
        <label>学习困难<input v-model="difficulties" maxlength="240"/></label>
        <details v-if="summaryDraft" class="summary-preview">
          <summary>查看根据档案生成的学习小结</summary>
          <p>{{summaryDraft}}</p>
          <button type="button" class="text-button" @click="adoptSummary" :disabled="busy || studyNote===summaryDraft">用这份草稿编辑</button>
          <button v-if="previousNote!==null" type="button" class="text-button" @click="studyNote=previousNote;previousNote=null">撤销替换</button>
        </details>
        <label style="grid-column:1/-1">给下次咨询的学习小结
          <textarea v-model="studyNote" maxlength="800" rows="3" style="width:100%;display:block" placeholder="写下最近学到哪里、遇到的困难，以及下次想继续讨论的问题。"/>
        </label>
        <p class="field-note" style="grid-column:1/-1">保存后，顾问可在当前培养方案的新会话中参考这份自述。清空后保存即可删除。</p>
        <button class="small-button" :disabled="busy">保存个人资料</button>
      </form>
      <h3>已确认的长期偏好</h3>
      <p v-if="!data.confirmed_preferences.length">暂无</p>
      <p v-for="item in data.confirmed_preferences" :key="item.memory_id">{{memoryContentLabel(item.content)}}</p>
    </template>
    <template v-else-if="tab==='diagnosis'">
      <p>{{data.diagnosis.limitations}}</p>
      <p v-if="data.diagnosis.record_status==='MISSING'">尚未提供修读记录，实际已获学分和毕业缺口未知。</p>
      <p v-else>按已录入记录，已通过 {{data.diagnosis.credits.PASSED}} 学分 · 在修 {{data.diagnosis.credits.IN_PROGRESS}} 学分</p>
      <p v-if="!data.catalog.activated">当前目录未激活，无法运行个人审核。</p>
      <p v-else>审核覆盖 {{data.diagnosis.audit?.coverage || 'PENDING'}}</p>
      <p v-if="!data.diagnosis.mandatory_known">目录中缺少可核验的逐门必修清单。</p>
      <p v-if="data.diagnosis.unknown_credits.length">学分待核验 {{data.diagnosis.unknown_credits.join('、')}}</p>
      <p v-if="data.diagnosis.mandatory_missing.length">目录中未记录通过的必修课程 {{data.diagnosis.mandatory_missing.join('、')}}</p>
      <ul v-if="data.diagnosis.audit">
        <li v-for="rule in data.diagnosis.audit.rule_issues" :key="rule.rule_id">
          {{ruleText[rule.status]}} · {{rule.message}}<small v-if="rule.source_ref">（{{rule.source_ref}}）</small>
        </li>
      </ul>
      <p>先更新修读记录，再按需向学业顾问查询未核验条件。</p>
    </template>
    <template v-else>
      <p>参考草稿可导出或继续调整。正式个人规划的授权与版本回滚通过已有会话执行。</p>
      <form v-if="sessionId && candidateId" class="course-form" @submit.prevent="saveDraft">
        <label>草稿名称<input v-model="title" maxlength="240" required/></label>
        <button class="small-button primary" :disabled="busy">{{draft?'保存为下一版本':'保存当前候选为参考草稿'}}</button>
        <button v-if="draft" type="button" class="text-button" @click="draft=null">另存新草稿</button>
      </form>
      <p v-else class="field-note">先在工作台生成并选中当前修读候选。</p>
      <p v-if="!data.drafts.length">暂无参考草稿。</p>
      <article v-for="item in data.drafts" :key="item.draft_id+':'+item.version" class="evidence-item">
        <strong>{{item.title}} · 第 {{item.version}} 版参考草稿</strong>
        <p>{{item.candidate.total_credits}} 学分 · {{item.candidate.course_codes.join('、')}}</p>
        <button class="text-button" @click="emit('continueDraft',item.candidate.course_codes)">在会话中继续调整</button>
        <button class="text-button" @click="download(item)">导出 CSV</button>
        <button v-if="item.version < newest(item)" class="text-button" :disabled="busy" @click="restoreDraft(item)">恢复为新草稿版本</button>
        <button v-if="candidateId && item.version===newest(item)" class="text-button" @click="draft=item;title=item.title">用当前候选更新此草稿</button>
      </article>
      <h3>正式个人规划历史</h3>
      <p v-if="!data.official.length">暂无已确认规划。</p>
      <p v-for="item in data.official" :key="item.plan_id+':'+item.version">{{item.plan_id}} · 第 {{item.version}} 版 · {{item.status==='confirmed'?'已确认':'已被后续版本替代'}}</p>
    </template>
  </template>
</template>

<style scoped>
.course-form textarea{display:block;width:100%;border:1px solid #bccdd3;border-radius:8px;padding:10px;line-height:1.5;resize:vertical}
.profile-fields{grid-template-columns:repeat(3,minmax(0,1fr))}
.record-fields{grid-template-columns:1.5fr 1fr 1fr auto}
.route-fields{grid-template-columns:1fr}
.history-option .text-button+.text-button,.summary-preview button+button{margin-left:14px}
@media(max-width:650px){.profile-fields,.record-fields{grid-template-columns:1fr}.history-option{flex-wrap:wrap}}
.summary-preview{grid-column:1/-1;padding:12px 16px;background:#f2f8f8;border-radius:10px}
.summary-preview summary{cursor:pointer;color:#146a75}
.summary-preview p{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7}
</style>
