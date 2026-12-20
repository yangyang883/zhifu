<script setup lang="ts">
import {computed,onMounted,ref,watch} from 'vue'
import {readCourseIntake,finishCourseIntake,type CourseIntake} from '../api/client'
import {sameCurriculum} from '../domain'
import type {CurriculumKey} from '../types/contracts'

const props=defineProps<{curriculum:CurriculumKey}>()
const emit=defineEmits<{saved:[]}>()
const data=ref<CourseIntake|null>(null), selected=ref<string[]>([]), query=ref('')
const busy=ref(false), error=ref(''), notice=ref('')
type Course = CourseIntake['courses'][number]
const category=ref(''), moduleName=ref('')
const list=ref<HTMLElement>()
const common=['通识课程','通修课程']
function courseModule(course:Course) {
  const group=course.group?.trim() || ''
  if(course.category==='通识课程'){
    return ['核心通识','选修通识','新生研讨课'].find(name=>group.startsWith(name)) || group || '其他通识'
  }
  if(course.category==='通修课程'){
    return ['政治理论与思想品德','英语','数学','体育与健康','信息技术','经管法','职业发展与创新创业'].find(name=>group.startsWith(name)) || group || '其他通修'
  }
  if(course.category==='专业课程'){
    if(group.includes('必修'))return '专业必修'
    if(group.includes('选修'))return '专业选修'
    return group || '其他专业课程'
  }
  return group || course.category || '未分类'
}
const categories=computed(()=>Array.from(new Set(data.value?.courses.map(c=>c.category).filter(Boolean))))
const priority=['专业必修','专业选修','核心通识','选修通识','新生研讨课','政治理论与思想品德','英语','数学','体育与健康','信息技术','经管法','职业发展与创新创业']
function rank(name:string){
  const index=priority.indexOf(name)
  return index<0 ? priority.length : index
}
const rows=computed(()=>(data.value?.courses ?? []).map(course=>{
  const name=courseModule(course)
  const group=course.group?.trim() || ''
  const subtitle=group.replace(/^(核心通识|选修通识)课程/,'').replace('新生研讨课新生研讨课','新生研讨课')
  return {course,name,subtitle,search:[course.name,course.code,course.category,group,name].join(' ').toLowerCase()}
}).sort((a,b)=>rank(a.name)-rank(b.name)))
const scopedRows=computed(()=>rows.value.filter(({course})=>!category.value ||
  (category.value==='通识通修' ? common.includes(course.category || '') : course.category===category.value)))
const modules=computed(()=>Array.from(new Set(scopedRows.value.map(row=>row.name))))
const chosen=computed(()=>new Set(selected.value))
const sections=computed(()=>{
  const q=query.value.trim().toLowerCase()
  const groups=new Map<string,{key:string;title:string;courses:Course[]}>()
  for(const {course,name,subtitle,search} of scopedRows.value){
    if((moduleName.value && name!==moduleName.value) || !search.includes(q))continue
    const key=JSON.stringify([course.category,name,subtitle])
    if(!groups.has(key)){
      const title=!subtitle ? name : subtitle.startsWith(name) ? subtitle : name+' · '+subtitle
      groups.set(key,{key,title,courses:[]})
    }
    groups.get(key)!.courses.push(course)
  }
  return [...groups.values()]
})
watch(category,()=>{moduleName.value=''})
watch([category,moduleName,query],()=>list.value?.scrollTo(0,0),{flush:'post'})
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
        <option v-if="common.every(c=>categories.includes(c))" value="通识通修">通识通修</option>
        <option v-for="item in categories" :key="item" :value="item">{{item}}</option>
      </select>
      <select v-model="moduleName" aria-label="筛选细分模块">
        <option value="">全部细分</option>
        <option v-for="item in modules" :key="item" :value="item">{{item}}</option>
      </select>
      <input v-model="query" type="search" aria-label="按课程名或代码搜索" placeholder="搜索课程名、代码或课程组">
    </div>
    <div ref="list" class="intake-list">
      <section v-for="section in sections" :key="section.key" class="intake-group">
        <h3>{{section.title}} <small>已选 {{section.courses.filter(c=>chosen.has(c.code)).length}} / {{section.courses.length}} 门</small></h3>
        <div class="intake-grid">
          <label v-for="course in section.courses" :key="course.code">
            <input type="checkbox" :value="course.code" v-model="selected" :disabled="busy">
            {{course.name}} <small>{{course.code}}</small>
          </label>
        </div>
      </section>
      <p v-if="!sections.length">当前目录没有匹配课程。</p>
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
.intake-list{max-height:clamp(220px,36vh,400px);overflow:auto;margin:10px 0 12px;padding:0 2px;scroll-padding-top:42px}
.intake-group + .intake-group{margin-top:10px}
.intake-group h3{position:sticky;top:0;z-index:1;display:flex;align-items:center;gap:8px;background:#f6fbf9;padding:7px 2px;margin:0;color:#226456;font-size:.92rem}
.intake-group h3 small{font-weight:400;white-space:nowrap}
.intake-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(220px,100%),1fr));gap:6px 12px}
.intake-list label:has(input:checked){border-color:#88c7b6;background:#eaf7f2}
.intake-list input[type=checkbox]{accent-color:#157b65}
.intake-list label{display:flex;align-items:center;gap:8px;padding:6px 8px;border-radius:8px;background:#ffffffb8;border:1px solid #e1efeb;min-width:0;font-size:.92rem;line-height:1.4;cursor:pointer}
.intake-list label:hover{background:#fff;border-color:#9fd0c4}
.intake-list small{color:#4d625d;margin-left:auto;flex-shrink:0}
.intake-list p{grid-column:1/-1;margin:8px 0}
.intake-actions{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
@keyframes intake-enter{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
@media(max-width:640px){.intake-filters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}.intake-filters select{min-width:0;max-width:100%;width:100%}.intake-filters input{grid-column:1/-1}}
@media(prefers-reduced-motion:reduce){.course-intake{animation:none}}
</style>
