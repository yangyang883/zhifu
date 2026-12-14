<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {localOptions,type LocalOption} from '../api/client'
import type {CurriculumKey} from '../types/contracts'
import {sameCurriculum} from '../domain'
const props=defineProps<{current:CurriculumKey;disabled:boolean}>()
const options=ref<LocalOption[]>([])
const year=ref(props.current.cohort),major=ref(props.current.major_code)
const slot=ref(sessionStorage.getItem('local-workspace')||'')
const years=computed(()=>[...new Set(options.value.map(o=>o.key.cohort))].sort())
const majors=computed(()=>new Map(options.value.filter(o=>o.key.cohort===year.value).map(o=>[o.key.major_code,o.name.split('（')[0].replace(/专业$/,'')])))
const tracks=computed(()=>options.value.filter(o=>o.key.cohort===year.value && o.key.major_code===major.value))
const target=computed(()=>tracks.value.find(o=>o.workspace===slot.value))
const changed=computed(()=>target.value && !sameCurriculum(target.value.key,props.current))
const error=ref('')
onMounted(async()=>{
  try{options.value=await localOptions()}catch{error.value='专业目录暂时不可用'}
})
function resetMajor(){major.value='';slot.value='-'}
function choose(){slot.value=tracks.value[0]?.workspace??'-'}
function open(){
  if(!changed.value || props.disabled)return
  if(!window.confirm('打开所选年级和专业的独立本机档案？已保存的课程、规划和记忆会留在原档案，未保存的内容会丢失。'))return
  sessionStorage.setItem('local-workspace',slot.value)
  window.location.reload()
}
</script>
<template>
  <div class="picker" v-if="options.length">
    <label class="context-select"><span class="eyebrow">年级</span>
      <select v-model="year" aria-label="年级" :disabled="disabled" @change="resetMajor">
        <option v-for="y in years" :key="y" :value="y">{{y}}级</option>
      </select>
    </label>
    <label class="context-select"><span class="eyebrow">专业</span>
      <select v-model="major" aria-label="专业" :disabled="disabled" @change="choose">
        <option value="" disabled>请选择专业</option>
        <option v-for="[code,name] in majors" :key="code" :value="code">{{name}}{{code.includes('+')?'（双学士）':''}}</option>
      </select>
    </label>
    <label class="context-select" v-if="tracks.length>1"><span class="eyebrow">培养方向</span>
      <select v-model="slot" aria-label="培养方向" :disabled="disabled">
        <option v-for="o in tracks" :key="o.workspace" :value="o.workspace">{{o.key.program_track==='none'?'普通班':o.key.program_track}}</option>
      </select>
    </label>
    <button v-if="changed" class="small-button primary" :disabled="disabled" @click="open">切换档案</button>
    <small v-if="changed || !target">尚未切换，仍使用原档案</small>
  </div>
  <span v-else>{{current.cohort}}级 · {{current.major_code}} {{error}}</span>
</template>
<style>
.contextbar:has(.picker){flex-wrap:wrap}
.picker{display:flex;align-items:center;flex-wrap:wrap;gap:10px 20px;min-width:0;max-width:100%}
.picker .context-select{display:grid;gap:4px;flex:none;max-width:100%}
.picker select{max-width:min(52vw,280px)!important;text-overflow:ellipsis}
.picker small{color:#886010}
</style>
