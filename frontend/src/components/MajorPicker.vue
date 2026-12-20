<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,watch} from 'vue'
import {localOptions,selectStudentCurriculum,verifyWorkspace,type LocalOption} from '../api/client'
import type {CurriculumKey} from '../types/contracts'
import {sameCurriculum} from '../domain'
const props=defineProps<{current:CurriculumKey;disabled:boolean;dirty:boolean;catalog?:LocalOption[];name?:string;accountMode?:boolean}>()
const emit=defineEmits<{pending:[value:boolean]}>()
const confirmLoss=ref(false)
const options=ref<LocalOption[]>([])
const year=ref(props.current.cohort), major=ref(props.current.major_code)
const slot=ref('')
const years=computed(()=>[...new Set(options.value.map(o=>o.key.cohort))].sort())
const majors=computed(()=>new Map(options.value.filter(o=>o.key.cohort===year.value)
  .map(o=>[o.key.major_code,o.name.split('（')[0]!.replace(/专业$/,'')])))
const tracks=computed(()=>options.value.filter(o=>o.key.cohort===year.value && o.key.major_code===major.value))
const target=computed(()=>tracks.value.find(o=>o.workspace===slot.value))
const changed=computed(()=>target.value && !sameCurriculum(target.value.key,props.current))
const error=ref(''), switching=ref(false)
const coverageText=(c?:string)=>c==='VERIFIED'?'完整覆盖':c==='PARTIAL'?'部分覆盖':'待核验'
let fallback:number|undefined
function accept(rows:LocalOption[]){
  const current=rows.find(o=>sameCurriculum(o.key,props.current))
  if(!current){
    error.value='未加载可切换档案，请使用项目启动脚本开启本机工作区。'
    return
  }
  if(!options.value.length)slot.value=current.workspace
  options.value=rows
  error.value=''
}
watch(()=>props.catalog,rows=>{
  if(rows?.length){
    clearTimeout(fallback)
    accept(rows)
  }
},{immediate:true})
async function load(){
  error.value=''
  try{
    const rows=await localOptions()
    if(!options.value.length)accept(rows)
  }catch(e){
    if(!options.value.length)error.value=e instanceof Error?e.message:'未能连接专业目录。'
  }
}
onMounted(()=>{if(!options.value.length)fallback=window.setTimeout(load,500)})
onUnmounted(()=>clearTimeout(fallback))
const incomplete=computed(()=>!!options.value.length && (!target.value || !!changed.value))
watch(incomplete,value=>emit('pending',value))
onUnmounted(()=>emit('pending',false))
function cancel(){
  year.value=props.current.cohort
  major.value=props.current.major_code
  slot.value=options.value.find(o=>sameCurriculum(o.key,props.current))?.workspace??'-'
  error.value=''
  confirmLoss.value=false
}
function resetMajor(){
  major.value=''
  slot.value='-'
  error.value=''
  confirmLoss.value=false
}
function choose(){
  slot.value=tracks.value.length===1?tracks.value[0]!.workspace:'-'
  void open()
}
async function open(approved=false){
  const option=target.value
  confirmLoss.value=false
  error.value=''
  if(!option || !changed.value || props.disabled || switching.value)return
  if(!approved && (props.dirty || document.querySelector('.course-intake input:checked'))){
    confirmLoss.value=true
    return
  }
  switching.value=true
  error.value=''
  try{
    if(props.accountMode){
      await selectStudentCurriculum(option.key.curriculum_id)
      sessionStorage.removeItem('local-workspace')
    }else{
      await verifyWorkspace(option)
      if(props.disabled || !sameCurriculum(option.key,target.value?.key))throw new Error("当前档案忙，请稍后重试。")
      if(option.workspace)sessionStorage.setItem('local-workspace',option.workspace)
      else sessionStorage.removeItem('local-workspace')
    }
    window.location.reload()
  }catch(e){
    error.value=e instanceof Error?e.message:'未切换，仍使用原档案。'
  }finally{switching.value=false}
}
</script>
<template>
  <div class="picker" v-if="options.length">
    <label class="context-select"><span class="eyebrow">入学年级</span>
      <select v-model="year" aria-label="年级" :disabled="disabled || switching" @change="resetMajor">
        <option v-for="y in years" :key="y" :value="y">{{y}}级</option>
      </select>
    </label>
    <label class="context-select"><span class="eyebrow">专业</span>
      <select v-model="major" aria-label="专业" :disabled="disabled || switching" @change="choose">
        <option value="" disabled>请选择专业</option>
        <option v-for="[code,name] in majors" :key="code" :value="code">{{name}}{{code.includes('+')?'（双学士）':''}}</option>
      </select>
    </label>
    <label class="context-select" v-if="tracks.length>1"><span class="eyebrow">培养方向</span>
      <select v-model="slot" aria-label="培养方向" :disabled="disabled || switching" @change="open()">
        <option value="-" disabled>请选择培养方向</option>
        <option v-for="o in tracks" :key="o.workspace" :value="o.workspace">{{o.key.program_track==='none'?'普通班':o.key.program_track}} · v{{o.version||o.key.curriculum_version}} · {{coverageText(o.coverage)}}</option>
      </select>
    </label>
    <small v-if="target" class="picker-scope"><span class="scope-dot" :class="target.official_verified?'verified':'pending'"></span>{{target.official_verified?'官方来源已核验':'来源待核验'}}<span class="scope-sep">·</span>培养规则{{coverageText(target.coverage)}}</small>
    <template v-if="incomplete">
      <small role="status" v-if="switching">正在载入 {{year}}级 {{target?.name}} 的档案…</small>
      <template v-else>
        <template v-if="confirmLoss">
          <small role="alert">切换后未保存的内容会丢失。已保存的记录留在原档案。</small>
          <button class="small-button primary" :disabled="disabled" @click="open(true)">放弃未保存内容并切换</button>
        </template>
        <button v-else-if="error" class="small-button" @click="open()">重试切换</button>
        <small v-else role="status">请继续选择{{major?'培养方向':'专业'}}，选好后自动载入档案。</small>
        <button class="text-button" @click="cancel">取消切换</button>
      </template>
    </template>
    <small v-if="error" role="alert">{{error}}</small>
  </div>
  <div v-else class="picker" role="status">
    <span>{{current.cohort}}级 · {{name || '当前专业'}}</span>
    <small>{{error || '正在加载年级与专业…'}}</small>
    <button v-if="error" class="small-button" @click="load">重新加载目录</button>
  </div>
</template>
<style>
.contextbar:has(.picker){flex-wrap:wrap}
.picker{display:flex;align-items:center;flex-wrap:wrap;gap:10px 20px;min-width:0;max-width:100%}
.picker .context-select{display:grid;gap:4px;flex:none;max-width:100%}
.picker select{max-width:min(52vw,280px)!important;text-overflow:ellipsis}
.picker small{color:#886010}
.picker .picker-scope{flex-basis:100%;color:#6b6b6b}
</style>
