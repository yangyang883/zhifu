<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,watch} from 'vue'
import {localOptions,verifyWorkspace,type LocalOption} from '../api/client'
import type {CurriculumKey} from '../types/contracts'
import {sameCurriculum} from '../domain'
const props=defineProps<{current:CurriculumKey;disabled:boolean;catalog?:LocalOption[];name?:string}>()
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
function resetMajor(){major.value='';slot.value='-';error.value=''}
function choose(){slot.value=tracks.value.find(o=>o.key.program_track==='none')?.workspace??tracks.value[0]?.workspace??'-';error.value=''}
async function open(){
  const option=target.value
  if(!option || !changed.value || props.disabled || switching.value)return
  if(!window.confirm('切换到 '+option.key.cohort+'级 '+option.name+'？已保存的课程、规划和记忆保留在原档案，未保存的内容会丢失。'))return
  switching.value=true
  error.value=''
  try{
    await verifyWorkspace(option)
    if(props.disabled || !sameCurriculum(option.key,target.value?.key))return
    if(option.workspace)sessionStorage.setItem('local-workspace',option.workspace)
    else sessionStorage.removeItem('local-workspace')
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
      <select v-model="slot" aria-label="培养方向" :disabled="disabled || switching">
        <option v-for="o in tracks" :key="o.workspace" :value="o.workspace">{{o.key.program_track==='none'?'普通班':o.key.program_track}}</option>
      </select>
    </label>
    <button v-if="changed" class="small-button primary" :disabled="disabled || switching" @click="open">{{switching?'正在核对…':'切换档案'}}</button>
    <small v-if="changed || !target">当前仍为 {{current.cohort}}级 {{name}}</small>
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
</style>
