<script setup lang="ts">
import {computed,onMounted,ref} from 'vue'
import {readCourseIntake,finishCourseIntake,type CourseIntake} from '../api/client'
import {sameCurriculum} from '../domain'
import type {CurriculumKey} from '../types/contracts'

const props=defineProps<{curriculum:CurriculumKey}>()
const emit=defineEmits<{saved:[]}>()
const data=ref<CourseIntake|null>(null), selected=ref<string[]>([]), query=ref('')
const busy=ref(false), error=ref(''), notice=ref('')
const category=ref('')
const categories=computed(()=>Array.from(new Set(data.value?.courses.map(c=>c.category).filter(Boolean))))
const filtered=computed(()=>{
  const q=query.value.trim().toLowerCase()
  return data.value?.courses.filter(c=>
    (!category.value || c.category===category.value) &&
    [c.name,c.code,c.group].join(' ').toLowerCase().includes(q)
  ) ?? []
})
async function load(){
  error.value=''
  try {
    const result=await readCourseIntake()
    if(sameCurriculum(result.curriculum,props.curriculum)) data.value=result
  } catch {error.value='课程目录暂未读到，你可以继续咨询，或重试。'}
}
async function finish(skip:boolean){
  if(!data.value || busy.value)return
  busy.value=true;error.value=''
  try {
    const result=await finishCourseIntake(data.value,skip?[]:selected.value)
    data.value.needed=false
    if(result.count){notice.value='已保存 '+result.count+' 门自报已通过课程，可在学业档案中修改。';emit('saved')}
  } catch(e){error.value=e instanceof Error?e.message:'保存失败，请重新读取。'}
  finally{busy.value=false}
}
onMounted(load)
</script>
<template>
  <section v-if="data?.needed" class="course-intake" aria-labelledby="course-intake-title">
    <h2 id="course-intake-title">你已经学完哪些课？</h2>
    <p>也可以直接在聊天框告诉我课名和成绩，一次说几门都行。</p>
    <p>选出已经通过的课程，顾问会据此调整推荐。在修和未通过的课程可以稍后在学业档案中补充。</p>
    <div class="intake-filters">
      <select v-model="category" aria-label="筛选课程分类">
        <option value="">全部分类</option>
        <option v-for="item in categories" :key="item" :value="item">{{item}}</option>
      </select>
      <input v-model="query" type="search" aria-label="按课程名或代码搜索" placeholder="搜索课程名、代码或课程组">
    </div>
    <div class="intake-list">
      <label v-for="course in filtered" :key="course.code">
        <input type="checkbox" :value="course.code" v-model="selected" :disabled="busy">
        {{course.name}} <small>{{course.code}}</small>
      </label>
      <p v-if="!filtered.length">当前目录没有匹配课程。</p>
    </div>
    <div class="intake-actions">
      <button class="small-button primary" :disabled="busy || !selected.length" @click="finish(false)">保存已选课程（{{selected.length}}）</button>
      <button class="text-button" :disabled="busy" @click="finish(true)">跳过，直接咨询</button>
    </div>
  </section>
  <p v-if="error" role="status">{{error}} <button class="text-button" @click="load">重试读取</button></p>
  <p v-if="notice" role="status">{{notice}}</p>
</template>
<style scoped>
.course-intake{margin:0 auto 20px;width:100%;padding:18px 22px;border:1px solid #c7ded8;border-radius:16px;text-align:left;background:#f6fbf9;animation:intake-enter .42s ease-out both}
.course-intake h2{margin:0;font-size:1.15rem}
.course-intake p{margin:5px 0 10px;font-size:.9rem;color:#4e6761}
.course-intake input[type=search]{width:100%;border:1px solid #acc5bd;border-radius:8px;padding:8px 10px;background:white}
.intake-filters{display:flex;gap:10px}.intake-filters select{min-width:140px;max-width:34%;border:1px solid #acc5bd;border-radius:8px;background:white}.intake-filters input{flex:1;min-width:0}
.intake-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:6px 14px;max-height:clamp(180px,30vh,320px);overflow:auto;margin:10px 0 12px;padding:4px 2px}
.intake-list label{display:flex;align-items:center;gap:8px;padding:6px 8px;border-radius:8px;background:#ffffffb8;border:1px solid #e1efeb;min-width:0;font-size:.92rem;line-height:1.4;cursor:pointer}
.intake-list label:hover{background:#fff;border-color:#9fd0c4}
.intake-list small{color:#4d625d;margin-left:auto;flex-shrink:0}
.intake-list p{grid-column:1/-1;margin:8px 0}
.intake-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
@keyframes intake-enter{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
@media(max-width:640px){.intake-filters{flex-direction:column}.intake-filters select{max-width:100%}.intake-list{grid-template-columns:1fr}}
@media(prefers-reduced-motion:reduce){.course-intake{animation:none}}
</style>
