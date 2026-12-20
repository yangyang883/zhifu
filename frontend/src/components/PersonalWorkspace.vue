<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { getPersonalWorkspace, editPersonalWorkspace, recognizeTimetable, saveCourseBatch, type PersonalWorkspace, type PersonalStatus, type PersonalDraft, type OcrDraftRow } from '../api/client'
import { memoryContentLabel, sameCurriculum, splitAnswer } from '../domain'
import type { CurriculumKey } from '../types/contracts'

const props = defineProps<{ tab:'profile'|'diagnosis'|'history'|'pathway'; curriculum:CurriculumKey|null;
  suggestion?:import('../domain').RouteSuggestion;answer?:string; sessionId?:string; candidateId?:string }>()
const emit = defineEmits<{ changed:[]; continueDraft:[codes:string[]] }>()
const data=ref<PersonalWorkspace|null>(null), busy=ref(false), error=ref(''), notice=ref('')
const grade=ref<number|''>('')
const code=ref(''), status=ref<PersonalStatus>('PASSED')
const ocrInputEl=ref<HTMLInputElement|null>(null)
const ocrBusy=ref(false)
const ocrError=ref('')
const ocrNotice=ref('')
const ocrDocType=ref<'timetable'|'transcript'|'unknown'|''>('')
const ocrRows=ref<OcrDraftRow[]>([])
const ocrSelectedCount=computed(()=>ocrRows.value.filter(r=>r.selected && r.code && r.status!=='UNKNOWN').length)

function optionLabel(courseCode:string){
  const found=(data.value?.course_options || []).find(c=>c.code===courseCode)
  return found ? `${found.name}（${found.code}）` : courseCode
}
async function onOcrFileChange(event:Event){
  const input=event.target as HTMLInputElement
  const file=input.files?.[0]
  input.value=''
  if(!file || ocrBusy.value)return
  ocrBusy.value=true;ocrError.value='';ocrNotice.value=''
  try{
    const res=await recognizeTimetable(file)
    ocrDocType.value=res.document_type
    ocrRows.value=res.rows.map(row=>({
      ...row,
      status: row.status==='UNKNOWN' ? 'PASSED' : row.status,
      selected: Boolean(row.code),
    }))
    ocrNotice.value=res.rows.length
      ? `${res.notice} 共识别出 ${res.rows.length} 门课程，请核对课程代码、修读状态与自报成绩后确认导入。`
      : '未在图片中识别到课程信息，请尝试更清晰的截图或直接在下方手动录入。'
  }catch(e){
    ocrError.value=e instanceof Error ? e.message : '图片识别失败，请重试或手动录入。'
  }finally{
    ocrBusy.value=false
  }
}
function clearOcrDraft(){
  ocrRows.value=[];ocrDocType.value='';ocrNotice.value='';ocrError.value=''
}
async function confirmOcrImport(){
  if(!data.value || busy.value || ocrBusy.value)return
  const chosen=ocrRows.value.filter(r=>r.selected && r.code && r.status!=='UNKNOWN')
  if(!chosen.length){
    ocrError.value='请至少勾选 1 门已匹配课程且已选择修读状态的记录。'
    return
  }
  busy.value=true;ocrError.value='';error.value='';notice.value=''
  try{
    const payload=chosen.map(r=>({
      code:r.code,
      status:r.status as PersonalStatus,
      ...(r.status!=='IN_PROGRESS' && r.grade!==null && (r.grade as unknown)!=='' ? {grade:Number(r.grade)} : {}),
    }))
    const updated=await saveCourseBatch(data.value.curriculum, data.value.state_version, payload)
    if (!sameCurriculum(updated.curriculum, props.curriculum)) throw new Error('培养方案已变化，请重新打开。')
    if (updated.state_version !== data.value.state_version) emit('changed')
    data.value=updated
    ocrRows.value=[];ocrDocType.value='';ocrNotice.value=''
    notice.value=`已将识别确认的 ${payload.length} 门课程导入为个人自报修读记录（未经教务核验）。`
  }catch(e){
    ocrError.value=e instanceof Error ? e.message : '导入失败，请核对成绩与修读状态后重试。'
  }finally{
    busy.value=false
  }
}
type CourseOption = NonNullable<PersonalWorkspace['course_options']>[number]
const pickerOpen=ref(false)
const pickerQuery=ref('')
const pickerCategory=ref('全部')
const pickerSearchEl=ref<HTMLInputElement|null>(null)
const pickerCategories=computed(()=>{
  const cats=new Set<string>()
  for(const item of data.value?.course_options || []){
    if(item.category) cats.add(item.category)
  }
  return ['全部',...Array.from(cats)]
})
const filteredCourseOptions=computed<CourseOption[]>(()=>{
  const list=data.value?.course_options || []
  const q=pickerQuery.value.trim().toLowerCase()
  return list.filter(item=>{
    if(pickerCategory.value!=='全部' && item.category!==pickerCategory.value) return false
    if(!q) return true
    return item.code.toLowerCase().includes(q)
      || item.name.toLowerCase().includes(q)
      || (item.group || '').toLowerCase().includes(q)
      || (item.category || '').toLowerCase().includes(q)
  })
})
const selectedCourseOption=computed(()=>{
  const target=code.value.trim().toUpperCase()
  if(!target) return null
  return (data.value?.course_options || []).find(item=>item.code.toUpperCase()===target) || null
})
function openCoursePicker(){
  pickerQuery.value=code.value.trim()
  pickerCategory.value='全部'
  pickerOpen.value=true
  setTimeout(()=>pickerSearchEl.value?.focus(), 0)
}
function closeCoursePicker(){
  pickerOpen.value=false
}
function chooseCourseOption(item:CourseOption){
  code.value=item.code
  pickerOpen.value=false
}
type WorkspaceRecord = PersonalWorkspace['records'][number]
const editingRecord=ref<WorkspaceRecord|null>(null)
const editStatus=ref<PersonalStatus>('PASSED')
const editGrade=ref<number|''>('')
const editError=ref('')
watch(editStatus, value => { if (value === 'IN_PROGRESS') editGrade.value = '' })
function openEditRecord(record:WorkspaceRecord){
  editingRecord.value=record
  editStatus.value=record.status
  editGrade.value=record.grade ?? ''
  editError.value=''
}
function closeEditRecord(){
  editingRecord.value=null
  editError.value=''
}
async function submitEditRecord(){
  if(!editingRecord.value || busy.value)return
  const target=editingRecord.value
  busy.value=true;editError.value='';error.value='';notice.value=''
  try{
    const parsedGrade = editStatus.value==='IN_PROGRESS' || editGrade.value==='' ? null : Number(editGrade.value)
    if(parsedGrade!==null && (!Number.isFinite(parsedGrade) || parsedGrade<0 || parsedGrade>100)){
      editError.value='自报成绩需在 0 到 100 之间。'
      return
    }
    await edit('/records/'+encodeURIComponent(target.code), 'PUT', {status:editStatus.value, grade:parsedGrade})
    editingRecord.value=null
    notice.value='自报修读记录已更新。'
  }catch(e){
    editError.value=e instanceof Error?e.message:'保存修改失败'
  }finally{busy.value=false}
}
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
        <div class="route-actions">
          <button class="small-button primary" :disabled="busy">保存</button>
        </div>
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
      <div class="profile-layout">
        <section class="profile-card profile-meta-card">
          <div class="profile-meta-chips">
            <span class="meta-pill" :class="data.catalog.activated ? 'pill-ok' : 'pill-warn'">目录{{data.catalog.activated ? '已激活' : '未激活'}}</span>
            <span class="meta-pill pill-neutral">{{data.catalog.coverage==='VERIFIED'?'已核验':data.catalog.coverage==='PARTIAL'?'部分核验':'待核验'}}</span>
            <span v-if="data.catalog.file" class="meta-pill pill-file">来源：{{data.catalog.file}}</span>
          </div>
          <p class="section-desc">当前为隔离开发身份。个人录入的已修/在修课程与自报成绩将同步用于学业诊断、个性化对话与课程推荐，学分取自培养方案及同届通识通修目录。</p>
        </section>

        <section class="profile-card ocr-card">
          <div class="profile-section-head">
            <div>
              <h3>图片识别录课（成绩单 / 课表 OCR）</h3>
              <p class="section-desc">上传成绩单或课表截图（PNG / JPG / WebP，8MB 以内），自动识别课程与成绩；识别后请核对修改再确认导入，导入后仍按个人自报修读记录保存（未经教务核验）。</p>
            </div>
            <div class="ocr-upload-actions">
              <input ref="ocrInputEl" type="file" accept="image/png,image/jpeg,image/webp" class="sr-only" aria-label="上传成绩单或课表截图" @change="onOcrFileChange"/>
              <button type="button" class="small-button primary" :disabled="ocrBusy || busy" @click="ocrInputEl?.click()">{{ocrBusy?'正在识别…':'上传截图识别'}}</button>
            </div>
          </div>
          <p v-if="ocrError" class="edit-record-error" role="alert">{{ocrError}}</p>
          <p v-if="ocrNotice" class="ocr-notice" role="status">{{ocrNotice}}</p>
          <div v-if="ocrRows.length" class="ocr-draft-wrap">
            <div class="ocr-draft-list">
              <div v-for="(row,idx) in ocrRows" :key="idx" class="ocr-draft-row" :class="{'ocr-unmatched':!row.code}">
                <label class="ocr-check"><input type="checkbox" v-model="row.selected" :disabled="!row.code"/><span>导入</span></label>
                <div class="ocr-course-col">
                  <strong>{{row.name}}</strong>
                  <small v-if="row.recognized_code" class="ocr-rec-code">识别代码：{{row.recognized_code}}</small>
                  <select aria-label="匹配目录课程" v-model="row.code" @change="row.selected = Boolean(row.code)">
                    <option value="">请选择匹配课程…</option>
                    <option v-for="opt in row.options" :key="'rec-'+opt" :value="opt">{{optionLabel(opt)}}</option>
                    <option v-for="c in (data.course_options || []).filter(item=>!row.options.includes(item.code))" :key="c.code" :value="c.code">{{c.name}}（{{c.code}}）</option>
                  </select>
                </div>
                <label class="ocr-field">修读状态
                  <select aria-label="识别修读状态" v-model="row.status" @change="row.status==='IN_PROGRESS' && (row.grade=null)">
                    <option value="PASSED">已通过</option>
                    <option value="IN_PROGRESS">在修</option>
                    <option value="FAILED">未通过</option>
                  </select>
                </label>
                <label class="ocr-field">自报成绩
                  <input type="number" min="0" max="100" step="any" v-model.number="row.grade" :disabled="row.status==='IN_PROGRESS'" placeholder="选填"/>
                </label>
              </div>
            </div>
            <div class="ocr-footer">
              <button type="button" class="small-button" :disabled="busy" @click="clearOcrDraft">清空识别结果</button>
              <button type="button" class="small-button primary" :disabled="busy || !ocrSelectedCount" @click="confirmOcrImport">确认导入为自报记录（{{ocrSelectedCount}} 门）</button>
            </div>
          </div>
        </section>

        <section class="profile-card">
          <div class="profile-section-head">
            <div>
              <h3>自报修读记录</h3>
              <p class="section-desc">录入已通过、在修或未通过的课程及百分制自报成绩；点击记录右侧「修改」可在弹窗中调整。</p>
            </div>
            <span class="section-count">共 {{data.records.length}} 条</span>
          </div>
          <form class="course-form record-fields" @submit.prevent="saveRecord">
            <label>修读课程
              <div class="course-code-input-wrap">
                <div class="course-code-field" :class="{'has-preview':!!selectedCourseOption}">
                  <input v-model="code" class="course-code-input" maxlength="60" required placeholder="输入代码或点击右侧检索课程"/>
                  <span v-if="selectedCourseOption" class="picked-course-inline" :title="selectedCourseOption.name + (selectedCourseOption.credits!=null?' · '+selectedCourseOption.credits+'学分':'') + (selectedCourseOption.category?' · '+selectedCourseOption.category:'')">{{selectedCourseOption.name}}<template v-if="selectedCourseOption.credits!=null"> · {{selectedCourseOption.credits}}学分</template><template v-if="selectedCourseOption.category"> · {{selectedCourseOption.category}}</template></span>
                </div>
                <button type="button" class="small-button picker-trigger" :disabled="busy" @click="openCoursePicker">检索课程</button>
              </div>
            </label>
            <label>修读状态<select aria-label="修读状态" v-model="status"><option value="PASSED">已通过</option><option value="FAILED">未通过</option><option value="IN_PROGRESS">在修</option></select></label>
            <label>自报成绩（选填）<input type="number" min="0" max="100" step="any" v-model="grade" :disabled="status==='IN_PROGRESS'" placeholder="百分制"/></label>
            <button class="small-button primary" :disabled="busy">保存自报记录</button>
          </form>
          <p v-if="!data.records.length" class="empty-inline">尚无修读记录，可在上方输入或检索课程添加。</p>
          <div v-else class="record-list">
            <div v-for="record in data.records" :key="record.code" class="history-option record-row">
              <div class="record-main">
                <div class="record-title-line">
                  <strong class="record-name">{{record.name || record.code}}</strong>
                  <span class="record-code">{{record.code}}</span>
                </div>
                <div class="record-meta-line">
                  <span class="meta-pill" :class="record.status==='PASSED'?'pill-ok':record.status==='FAILED'?'pill-danger':'pill-warn'">{{statusText[record.status]}}</span>
                  <span v-if="record.grade!=null" class="meta-pill pill-score">{{record.grade}} 分</span>
                  <span class="meta-pill pill-neutral">{{record.credits ?? '未知'}} 学分</span>
                  <span class="record-source">{{record.source_type==='VERIFIED'?'已核验':'个人自报'}}</span>
                </div>
              </div>
              <div v-if="record.source_type==='USER_DECLARED'" class="record-actions">
                <button type="button" class="small-button" :disabled="busy" @click="openEditRecord(record)">修改</button>
                <button type="button" class="text-button danger-link" :aria-label="'删除 ' + record.code" :disabled="busy" @click="removeRecord(record.code)">删除</button>
              </div>
            </div>
          </div>
          <div v-if="data.diagnosis.record_status && data.diagnosis.record_status!=='VERIFIED_COMPLETE'" class="completeness-bar">
            <span class="completeness-text">修读记录完整性：<strong>{{data.diagnosis.record_status==='NO_PASSES'?'自报尚未通过任何课程':data.diagnosis.record_status==='DECLARED_COMPLETE'?'自报已录全':data.records.length?'暂按部分记录自查':'尚未提供记录'}}</strong></span>
            <div class="completeness-actions">
              <button v-if="data.records.length && data.diagnosis.record_status==='PARTIAL'" class="small-button" :disabled="busy" @click="declareRecords('DECLARED_COMPLETE')">我已录全修读记录</button>
              <button v-if="!data.records.some(r=>r.status==='PASSED') && data.diagnosis.record_status!=='NO_PASSES'" class="small-button" :disabled="busy" @click="declareRecords('NO_PASSES')">我确认尚未通过任何课程</button>
              <button v-if="['DECLARED_COMPLETE','NO_PASSES'].includes(data.diagnosis.record_status)" class="small-button" :disabled="busy" @click="declareRecords('RESET')">撤回声明</button>
            </div>
          </div>
        </section>

        <section class="profile-card">
          <div class="profile-section-head">
            <div>
              <h3>自动学业记忆</h3>
              <p class="section-desc">开启后，从聊天中自动整理你自述的长期目标、学习基础和偏好供后续咨询使用；关闭仅暂停记录，不删除已有数据。</p>
            </div>
            <button class="small-button" :disabled="busy" @click="memoryEdit()">{{data.memory?.enabled?'关闭自动记忆':'开启自动记忆'}}</button>
          </div>
          <div v-if="data.memory?.enabled && data.memory.items.length" class="memory-edit-list">
            <div v-for="item in data.memory.items" :key="item.kind" class="memory-edit-row">
              <label><span>{{labels[item.kind]}}</span><input v-model="item.value" maxlength="72"/></label>
              <button class="small-button" :disabled="busy||!item.value" @click="memoryEdit(item.kind,item.value)">更新</button>
              <button class="text-button danger-link" :disabled="busy" @click="memoryEdit(item.kind)">删除</button>
            </div>
          </div>
          <p v-else-if="data.memory?.enabled" class="empty-inline">已开启自动记忆，当前暂无已整理的长期自述条目。</p>
        </section>

        <section class="profile-card">
          <div class="profile-section-head">
            <div>
              <h3>个人目标与学习小结</h3>
              <p class="section-desc">保存后，顾问会在当前培养方案的新会话中参考这些背景；清空后保存即可删除。</p>
            </div>
          </div>
          <form class="course-form profile-fields" @submit.prevent="saveProfile">
            <label>发展目标<input v-model="goal" maxlength="240" placeholder="例如：数据工程 / 研究生深造"/></label>
            <label>能力自述<input v-model="strengths" maxlength="240" placeholder="例如：Python、统计建模较顺手"/></label>
            <label>学习困难<input v-model="difficulties" maxlength="240" placeholder="例如：高数推导、英语写作偏弱"/></label>
            <label class="full-span">给下次咨询的学习小结
              <textarea v-model="studyNote" maxlength="800" rows="3" placeholder="写下最近学到哪里、遇到的困难，以及下次想继续讨论的问题。"/>
            </label>
            <div class="form-footer-row full-span">
              <button class="small-button primary" :disabled="busy">保存个人资料</button>
            </div>
          </form>
          <details v-if="summaryDraft" class="summary-preview">
            <summary>查看根据档案生成的学习小结草稿</summary>
            <p>{{summaryDraft}}</p>
            <div class="summary-actions">
              <button type="button" class="text-button" @click="adoptSummary" :disabled="busy || studyNote===summaryDraft">用这份草稿编辑</button>
              <button v-if="previousNote!==null" type="button" class="text-button" @click="studyNote=previousNote;previousNote=null">撤销替换</button>
            </div>
          </details>
        </section>

        <section class="profile-card">
          <div class="profile-section-head">
            <div>
              <h3>已确认的长期偏好</h3>
              <p class="section-desc">通过对话正式授权确认的长期选课/学分偏好会列在这里。</p>
            </div>
          </div>
          <p v-if="!data.confirmed_preferences.length" class="empty-inline">暂无已确认的长期偏好。</p>
          <ul v-else class="confirmed-pref-list">
            <li v-for="item in data.confirmed_preferences" :key="item.memory_id">{{memoryContentLabel(item.content)}}</li>
          </ul>
        </section>
      </div>
      <div v-if="pickerOpen" class="modal-backdrop" @click.self="closeCoursePicker" @keydown.esc="closeCoursePicker">
        <div class="modal course-picker-modal" role="dialog" aria-modal="true" aria-labelledby="course-picker-title">
          <header>
            <div>
              <span class="eyebrow">培养方案与通识通修目录</span>
              <h2 id="course-picker-title">检索课程</h2>
            </div>
            <button type="button" class="icon-button" aria-label="关闭选课弹窗" @click="closeCoursePicker">✕</button>
          </header>
          <div class="picker-toolbar">
            <input ref="pickerSearchEl" v-model="pickerQuery" class="picker-search-input" aria-label="搜索课程名称或代码" placeholder="输入课程名称、代码或分组关键词筛选…"/>
            <div v-if="pickerCategories.length > 2" class="picker-cats" role="tablist" aria-label="按课程类别筛选">
              <button v-for="cat in pickerCategories" :key="cat" type="button" class="picker-cat-btn" :class="{active:pickerCategory===cat}" @click="pickerCategory=cat">{{cat}}</button>
            </div>
          </div>
          <p class="picker-count">共找到 {{filteredCourseOptions.length}} 门课程</p>
          <div v-if="filteredCourseOptions.length" class="picker-list">
            <button v-for="item in filteredCourseOptions.slice(0, 120)" :key="item.code" type="button" class="picker-item" :class="{selected:code.trim().toUpperCase()===item.code.toUpperCase()}" @click="chooseCourseOption(item)">
              <div class="picker-item-main">
                <strong>{{item.name}}</strong>
                <span class="record-code">{{item.code}}</span>
              </div>
              <div class="picker-item-meta">
                <span v-if="item.category" class="meta-pill pill-neutral">{{item.category}}</span>
                <span v-if="item.attribute" class="meta-pill pill-score">{{item.attribute}}</span>
                <span v-if="item.credits!=null" class="meta-pill pill-ok">{{item.credits}} 学分</span>
                <span v-if="item.group" class="picker-item-group">{{item.group}}</span>
              </div>
            </button>
            <p v-if="filteredCourseOptions.length > 120" class="picker-more-hint">结果较多，仅展示前 120 门；请输入更精确的关键词缩小范围。</p>
          </div>
          <p v-else class="empty-inline">没有匹配的课程，可清空关键词或切换分类查看。</p>
        </div>
      </div>
      <div v-if="editingRecord" class="modal-backdrop" @click.self="closeEditRecord" @keydown.esc="closeEditRecord">
        <div class="modal record-edit-modal" role="dialog" aria-modal="true" aria-labelledby="edit-record-title">
          <header>
            <div>
              <span class="eyebrow">修改自报修读记录</span>
              <h2 id="edit-record-title">{{editingRecord.name || editingRecord.code}}</h2>
            </div>
            <button type="button" class="icon-button" aria-label="关闭弹窗" @click="closeEditRecord">✕</button>
          </header>
          <p class="field-note" style="margin-top:0">课程代码：<strong>{{editingRecord.code}}</strong> · 学分：{{editingRecord.credits ?? '未知'}} · 个人自报</p>
          <form class="edit-record-form" @submit.prevent="submitEditRecord">
            <label>修读状态
              <select aria-label="修改修读状态" v-model="editStatus">
                <option value="PASSED">已通过</option>
                <option value="FAILED">未通过</option>
                <option value="IN_PROGRESS">在修</option>
              </select>
            </label>
            <label>自报成绩（选填，百分制）
              <input type="number" min="0" max="100" step="any" v-model="editGrade" :disabled="editStatus==='IN_PROGRESS'" placeholder="留空表示暂不填写"/>
            </label>
            <p v-if="editError" class="edit-record-error" role="alert">{{editError}}</p>
            <div class="edit-record-actions">
              <button type="button" class="small-button" :disabled="busy" @click="closeEditRecord">取消</button>
              <button type="submit" class="small-button primary" :disabled="busy">保存修改</button>
            </div>
          </form>
        </div>
      </div>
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
.profile-layout{display:grid;gap:18px;margin-top:14px}
.profile-card{background:#fbfdfd;border:1px solid #e3ecef;border-radius:14px;padding:20px 22px;display:grid;gap:14px}
.profile-meta-card{background:#f4fafb;border-color:#d7eaef;padding:16px 20px;gap:10px}
.profile-meta-chips{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.profile-section-head{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;flex-wrap:wrap}
.profile-section-head h3{margin:0 0 4px;font-size:16px;font-weight:650;color:#1f3844;line-height:1.4}
.section-desc{margin:0;font-size:13.5px;line-height:1.65;color:#5f7580}
.section-count{font-size:12.5px;color:#007e98;background:#e5f4f7;border-radius:999px;padding:3px 10px;font-weight:500;white-space:nowrap}
.meta-pill{display:inline-flex;align-items:center;font-size:12.5px;line-height:1.3;padding:3px 9px;border-radius:999px;font-weight:500}
.pill-ok{background:#e6f6ee;color:#197149}
.pill-warn{background:#fbf4e2;color:#8a681e}
.pill-danger{background:#fcecec;color:#b24a4a}
.pill-score{background:#e7f5f8;color:#007791}
.pill-neutral{background:#edf3f5;color:#556d78}
.pill-file{background:#fff;border:1px solid #d9e7eb;color:#4a6571;font-weight:400}
.course-form{margin-top:0}
.course-form textarea{display:block;width:100%;border:1px solid #cddce1;border-radius:8px;padding:10px 12px;line-height:1.6;resize:vertical;margin-top:6px;background:#fff}
.profile-fields{grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.record-fields{grid-template-columns:2.2fr 1fr 1fr auto;gap:12px;align-items:end}
.record-fields>label{display:flex;flex-direction:column;min-width:0}
.record-fields input:not(.course-code-input),.record-fields select{height:38px;margin-top:6px;box-sizing:border-box}
.record-fields .small-button{height:38px;box-sizing:border-box}
.route-fields{grid-template-columns:1fr}
.route-actions{display:flex;justify-content:flex-start}
.route-actions .small-button{width:auto;min-width:88px;justify-content:center}
.course-code-input-wrap{display:flex;gap:8px;align-items:center;margin-top:6px}
.course-code-field{flex:1;min-width:0;height:38px;display:flex;align-items:center;gap:8px;padding:0 10px;border:1px solid var(--border);border-radius:6px;background:#fff;transition:border-color .15s,box-shadow .15s}
.course-code-field:focus-within{border-color:#0095b6;box-shadow:0 0 0 3px rgba(0,149,182,.12)}
.course-code-input{border:0!important;padding:0!important;margin:0!important;height:100%!important;outline:none!important;background:transparent;font-size:14px;color:#1f3844;flex:1;min-width:72px}
.course-code-field.has-preview .course-code-input{flex:0 1 92px;min-width:68px;font-weight:500}
.picked-course-inline{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12.5px;color:#0e748a;background:#edf7f9;padding:3px 8px;border-radius:5px;line-height:1.35;text-align:left}
.picker-trigger{flex-shrink:0;white-space:nowrap}
.course-picker-modal{width:640px;max-width:100%;max-height:82vh;display:flex;flex-direction:column}
.picker-toolbar{display:grid;gap:10px;margin-top:12px}
.picker-search-input{width:100%;font-size:14.5px;border:1px solid #cddce1;border-radius:9px;padding:9px 12px;background:#fff;color:#1f3844}
.picker-search-input:focus{outline:none;border-color:#007e98;box-shadow:0 0 0 3px rgba(0,126,152,.12)}
.picker-cats{display:flex;flex-wrap:wrap;gap:6px}
.picker-cat-btn{border:1px solid #d5e3e7;background:#f7fafb;color:#4a6571;border-radius:999px;padding:4px 11px;font-size:12.5px;cursor:pointer;transition:all .15s}
.picker-cat-btn:hover{border-color:#9fc5d0;color:#1f3844}
.picker-cat-btn.active{background:#007e98;border-color:#007e98;color:#fff;font-weight:500}
.picker-count{margin:10px 0 8px;font-size:12.5px;color:#68808b}
.picker-list{display:grid;gap:8px;overflow-y:auto;padding-right:4px;max-height:46vh}
.picker-item{text-align:left;background:#fff;border:1px solid #e1ebee;border-radius:10px;padding:11px 14px;display:grid;gap:6px;cursor:pointer;transition:border-color .15s,background .15s}
.picker-item:hover{border-color:#007e98;background:#f4fafb}
.picker-item.selected{border-color:#007e98;background:#eaf6f9}
.picker-item-main{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.picker-item-main strong{font-size:14.5px;font-weight:600;color:#1f3844}
.picker-item-meta{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.picker-item-group{font-size:12px;color:#748a94}
.picker-more-hint{margin:4px 0 0;font-size:12.5px;color:#68808b;text-align:center}
.ocr-card{background:#f7fbfc;border-color:#d7e8ee}
.ocr-upload-actions{display:flex;align-items:center;gap:8px;flex-shrink:0}
.ocr-notice{margin:0;padding:9px 12px;border-radius:9px;background:#eaf6f9;border:1px solid #cce6ee;color:#146a75;font-size:13px;line-height:1.6}
.ocr-draft-wrap{display:grid;gap:12px}
.ocr-draft-list{display:grid;gap:8px;max-height:360px;overflow-y:auto;padding-right:4px}
.ocr-draft-row{display:grid;grid-template-columns:auto 2fr 1fr 0.9fr;gap:10px;align-items:end;padding:11px 13px;background:#fff;border:1px solid #dfeaee;border-radius:10px}
.ocr-draft-row.ocr-unmatched{border-color:#ebd6aa;background:#fffdf6}
.ocr-check{display:flex;align-items:center;gap:5px;font-size:13px;color:#526b77;padding-bottom:8px;white-space:nowrap}
.ocr-course-col{display:grid;gap:4px;min-width:0}
.ocr-course-col strong{font-size:14px;color:#1f3844}
.ocr-rec-code{font-size:12px;color:#68808b}
.ocr-course-col select,.ocr-field select,.ocr-field input{width:100%;height:34px;font-size:13.5px;border:1px solid #d5e3e7;border-radius:6px;padding:4px 8px;background:#fff}
.ocr-field{display:grid;gap:4px;font-size:12.5px;color:#667d88;min-width:0}
.ocr-footer{display:flex;justify-content:flex-end;gap:10px;flex-wrap:wrap}
@media(max-width:760px){.ocr-draft-row{grid-template-columns:1fr}}
.full-span{grid-column:1/-1}
.form-footer-row{display:flex;justify-content:flex-end}
.record-list{display:grid;gap:10px}
.record-row{margin:0;padding:13px 16px;background:#fff;border:1px solid #e1ebee;border-radius:11px;display:flex;align-items:center;justify-content:space-between;gap:14px}
.record-main{min-width:0;display:grid;gap:7px}
.record-title-line{display:flex;align-items:baseline;gap:8px;flex-wrap:wrap}
.record-name{font-size:15px;font-weight:600;color:#1f3844;display:inline}
.record-code{font-size:12.5px;color:#68808b;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;background:#f1f6f8;padding:1px 6px;border-radius:5px}
.record-meta-line{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
.record-source{font-size:12.5px;color:#7a909a}
.record-actions{display:grid;grid-template-columns:56px 44px;gap:10px;align-items:center;justify-items:center;flex-shrink:0}
.record-actions .small-button{width:100%;justify-content:center}
.record-actions .text-button{width:100%;justify-content:center}
.danger-link{color:#b55151}
.completeness-bar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding-top:12px;border-top:1px dashed #dde8ec}
.completeness-text{font-size:13.5px;color:#526b77}
.completeness-actions{display:flex;gap:8px;flex-wrap:wrap}
.memory-edit-list{display:grid;gap:10px}
.memory-edit-row{display:grid;grid-template-columns:1fr auto auto;gap:10px;align-items:end}
.memory-edit-row label{display:grid;gap:5px;font-size:13.5px;color:#526b77}
.memory-edit-row input{border:1px solid #d5e3e7;border-radius:7px;padding:7px 10px;background:#fff;font-size:14px}
.empty-inline{margin:0;padding:12px 14px;border-radius:10px;background:#f3f7f8;color:#738892;font-size:13.5px;line-height:1.6}
.confirmed-pref-list{margin:0;padding-left:18px;display:grid;gap:6px;font-size:14px;color:#3b5560;line-height:1.65}
.summary-preview{grid-column:1/-1;padding:13px 16px;background:#eef7f8;border:1px solid #d5e9ed;border-radius:10px}
.summary-preview summary{cursor:pointer;color:#146a75;font-size:13.5px;font-weight:500}
.summary-preview p{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.7;margin:10px 0 8px;font-size:13.5px;color:#37515c}
.summary-actions{display:flex;gap:14px;flex-wrap:wrap}
.record-edit-modal{width:460px;max-width:100%}
.edit-record-form{display:grid;gap:14px;margin-top:14px}
.edit-record-form label{display:grid;gap:6px;font-size:14px;color:#526b77}
.edit-record-form input,.edit-record-form select{width:100%;font-size:15px;border:1px solid #d5e3e7;border-radius:8px;padding:9px 10px;background:#fff}
.edit-record-error{margin:0;padding:8px 10px;border-radius:8px;background:#fff3f2;border:1px solid #f2d7d4;color:#a95757;font-size:13px}
.edit-record-actions{display:flex;justify-content:flex-end;gap:10px;margin-top:6px}
@media(max-width:760px){.profile-fields,.record-fields{grid-template-columns:1fr}.record-row{flex-direction:column;align-items:flex-start}.memory-edit-row{grid-template-columns:1fr auto auto}}
</style>
