<script setup lang="ts">
import {ref, computed, onMounted, watch} from 'vue'
import {getPersonalWorkspace, saveCourseBatch, type CourseDraftRow, type PersonalWorkspace, type PersonalStatus} from '../api/client'
import type {CurriculumKey} from '../types/contracts'
import {sameCurriculum} from '../domain'

const props=defineProps<{draft:CourseDraftRow[];sheetStatus?:PersonalStatus;curriculum:CurriculumKey;busy:boolean}>()
const emit=defineEmits<{saved:[];open:[value:boolean]}>()
const snapshot=ref<PersonalWorkspace>()
const error=ref(''), receipt=ref(''), saving=ref(false)
const rows=ref(props.draft.map(r=>({...r,grade:r.grade??'' as number|string})))
const courses=computed(()=>snapshot.value?.course_options||[])
function choices(options:string[]){
  const rank=(code:string)=>options.includes(code)?options.indexOf(code):options.length
  return [...courses.value].sort((a,b)=>rank(a.code)-rank(b.code))
}
function previous(code:string){return snapshot.value?.records.find(c=>c.code===code)}
const labels={PASSED:'已通过',FAILED:'未通过',IN_PROGRESS:'在修'}
const duplicate=computed(()=>rows.value.some((r,i)=>r.code && rows.value.findIndex(other=>other.code===r.code)!==i))
const selected=computed(()=>rows.value.filter(r=>r.code && r.status!=='UNKNOWN' && previous(r.code)?.source_type!=='VERIFIED'))
const ready=computed(()=>snapshot.value && selected.value.length && !duplicate.value)
const saved=ref<string[]>([])
function markUnknown(status:PersonalStatus){
  for(const r of rows.value)if(r.status==='UNKNOWN' && previous(r.code)?.source_type!=='VERIFIED' && !(status==='IN_PROGRESS' && r.grade!==''))r.status=status
}
watch(()=>props.sheetStatus,status=>{if(status && !receipt.value)markUnknown(status)})
watch(()=>!receipt.value && rows.value.some(r=>r.status==='UNKNOWN'),open=>emit('open',open),{immediate:true})
async function load(){
  error.value=''
  try{
    const data=await getPersonalWorkspace()
    if(!sameCurriculum(data.curriculum,props.curriculum))throw new Error('培养方案变了，请重新发一次课程。')
    snapshot.value=data
    for(const row of rows.value){
      if(!courses.value.some(c=>c.code===row.code))row.code=''
    }
  }catch(e){error.value=(e as Error).message}
}
onMounted(load)
async function save(){
  if(!ready.value||saving.value||props.busy||!snapshot.value)return
  saving.value=true
  error.value=''
  try{
    const confirmed=selected.value
    const records=confirmed.map(r=>({code:r.code,status:r.status as PersonalStatus,
      grade:r.grade==='' || r.status==='IN_PROGRESS'?undefined:Number(r.grade)}))
    snapshot.value=await saveCourseBatch(props.curriculum,snapshot.value.state_version,records)
    saved.value.push(...records.map(r=>r.code+'（'+labels[r.status]+'）'))
    rows.value=rows.value.filter(r=>!confirmed.includes(r))
    if(!rows.value.length)receipt.value='已保存到个人档案：'+saved.value.join('、')
    emit('saved')
  }catch(e){error.value=(e as Error).message}
  finally{saving.value=false}
}
</script>
<template>
  <p v-if="receipt" role="status">{{receipt}}</p>
  <form v-else class="course-sheet" aria-label="核对修读记录" @submit.prevent="save">
    <strong>修读记录 · 已匹配 {{rows.filter(r=>r.code).length}} / {{rows.length}} 门</strong>
    <small v-if="saved.length" role="status">已保存到个人档案：{{saved.join('、')}}</small>
    <small v-if="rows.some(r=>r.status==='UNKNOWN')">可以直接告诉我这些课的修读情况，也可以在下面选。</small>
    <small>只保存对上课名、选好状态的课，其他课可以稍后再补。</small>
    <div v-if="rows.some(r=>r.status==='UNKNOWN')" class="edit-line">
      <button type="button" class="small-button" :disabled="saving" @click="markUnknown('PASSED')">未选的都已通过</button>
      <button type="button" class="small-button" :disabled="saving" @click="markUnknown('IN_PROGRESS')">未选的都在修</button>
    </div>
    <fieldset v-for="(r,i) in rows" :key="i" :disabled="saving">
      <legend>{{r.course}}</legend>
      <small v-if="!r.code">{{r.options.length?'有相近的课，请核对名称和编号。':'没找到对应课名，可以先留空。'}}</small>
      <select v-model="r.code" aria-label="匹配课程">
        <option value="">请选择对应课程</option>
        <option v-for="c in choices(r.options)" :key="c.code" :value="c.code">{{c.name}} · {{c.code}}</option>
      </select>
      <div class="edit-line">
        <select v-model="r.status" aria-label="修读情况" @change="r.status==='IN_PROGRESS' && (r.grade='')">
          <option value="UNKNOWN">选修读状态</option>
          <option v-for="(name,value) in labels" :key="value" :value="value">{{name}}</option>
        </select>
        <input v-if="r.status!=='IN_PROGRESS'" v-model.number="r.grade" aria-label="成绩" type="number" min="0" max="100" step="any" placeholder="成绩（选填）"/>
        <button type="button" class="text-button" @click="rows.splice(i,1)">移除</button>
      </div>
      <small v-if="previous(r.code)?.source_type==='VERIFIED'">学校已核验，不能修改。请移除这一行。</small>
      <small v-else-if="previous(r.code)">将更新原记录：{{labels[previous(r.code)!.status]}} {{previous(r.code)?.grade ?? ''}}。状态不变时留空保留原分数，改变状态会清除原分数。</small>
    </fieldset>
    <small v-if="duplicate">同一门课只保留一条就好。</small>
    <p v-if="error" role="alert">{{error}} <button class="text-button" type="button" @click="load">重新核对</button></p>
    <div class="edit-line">
      <button type="submit" class="small-button primary" :disabled="!ready || busy || saving || !!error">确认保存 {{selected.length}} 门课</button>
      <button type="button" class="text-button" :disabled="saving" @click="receipt=saved.length?'已保存到个人档案：'+saved.join('、'):'已取消，档案没变。'">取消</button>
    </div>
  </form>
</template>
<style scoped>
.course-sheet{display:grid;gap:10px;padding:16px;background:#f3faf9;border:1px solid #cce8e4;border-radius:16px;margin:12px 0;max-width:600px;min-width:0;grid-template-columns:minmax(0,1fr)}
fieldset{display:grid;min-width:0;margin:0;padding:8px 0;border:0;gap:8px;grid-template-columns:minmax(0,1fr)}
legend{font-weight:600;overflow-wrap:anywhere}
.edit-line{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
select,input{min-width:0;max-width:100%;border:1px solid #c9deda;border-radius:8px;padding:8px;background:white;color:#22464a;font:inherit;font-size:14px}
input{width:120px}small{color:#506a71;line-height:1.6}
.course-sheet{container-type:inline-size}
@container (min-width:470px){
  fieldset{grid-template-columns:minmax(0,1fr) auto;align-items:center}
  fieldset small{grid-column:1/-1}
  input{width:110px}
}
</style>
