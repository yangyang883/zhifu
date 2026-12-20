<script setup lang="ts">
import { computed } from 'vue'
import type { CreditProgressModule } from '../domain'

const props = defineProps<{ modules: CreditProgressModule[] }>()
const rows = computed(() => props.modules.filter(m => m.nested && m.category === '专业课程'))
const groups = computed(() => {
  const byType = new Map<string, CreditProgressModule[]>()
  for (const row of rows.value) {
    const type = row.name.includes('必修') ? '专业必修' : row.name.includes('选修') ? '专业选修' : '其他专业要求'
    if (!byType.has(type)) byType.set(type, [])
    byType.get(type)!.push(row)
  }
  return Array.from(byType, ([name, items]) => ({
    name, items,
    required: items.every(m => m.required != null) ? items.reduce((sum, m) => sum + m.required!, 0) : null,
  }))
})
const incomplete = computed(() => {
  const parent = props.modules.find(m => !m.nested && m.category === '专业课程')
  return parent && (rows.value.some(m => m.mapped_courses === 0 || m.required == null)
    || Math.abs(rows.value.reduce((sum, m) => sum + m.earned, 0) - parent.earned) > 0.01
    || (parent.required != null && Math.abs(rows.value.reduce((sum, m) => sum + (m.required ?? 0), 0) - parent.required) > 0.01))
})
</script>

<template>
  <section v-if="rows.length" class="major-breakdown" aria-label="专业课程学分明细">
    <div v-for="group in groups" :key="group.name" class="major-group">
      <div class="major-heading">
        <strong>{{group.name}}</strong>
        <span v-if="group.required != null && !incomplete">要求 {{group.required}} 学分</span>
      </div>
      <div v-for="m in group.items" :key="m.name" class="major-item">
        <div class="major-line">
          <span>{{m.name.replace(/课程(必修|选修)课$/, '$1')}}</span>
          <span v-if="m.mapped_courses === 0">课程归属待核实 · 要求 {{m.required ?? '待核实'}}</span>
          <span v-else>
            <b>{{m.earned}} / {{m.required ?? '—'}}</b> 学分
            <template v-if="m.in_progress"> · 在修 {{m.in_progress}}</template>
            <span v-if="m.remaining == null"> · 要求待核实</span>
            <span v-else-if="m.remaining" class="gap"> · {{m.status === 'estimate' ? '估计差' : '差'}} {{m.remaining}}</span>
            <span v-else class="met"> · 已修满</span>
          </span>
        </div>
        <div v-if="m.required && m.mapped_courses !== 0" class="major-track" role="progressbar"
          :aria-label="m.name" :aria-valuenow="Math.min(m.earned, m.required)" :aria-valuemax="m.required">
          <span :style="{width: Math.min(100, 100 * m.earned / m.required) + '%'}"></span>
        </div>
      </div>
    </div>
    <small>{{incomplete ? '部分课程或要求未能对应，请结合培养方案核对。' : '按已通过学分计算，各项单独核对，超修学分不抵扣其他项。'}}</small>
  </section>
  <small v-else-if="modules.some(m => m.category === '专业课程')" class="major-note">当前方案暂无专业必修、选修明细，请核对培养方案。</small>
</template>

<style scoped>
.major-breakdown { display:grid; gap:12px; margin:10px 0; padding:12px; background:#fff; border:1px solid #dfe8ee; border-radius:10px; color:#36505c; font-size:13px; }
.major-group { display:grid; gap:8px; }
.major-group + .major-group { border-top:1px solid #ebeff3; padding-top:10px; }
.major-heading,.major-line { display:flex; flex-wrap:wrap; justify-content:space-between; align-items:baseline; gap:4px 12px; }
.major-heading { color:#514a93; }
.major-line { font-size:12.5px; font-variant-numeric:tabular-nums; }
.major-track { margin-top:5px; height:5px; background:#edf0f6; border-radius:6px; overflow:hidden; }
.major-track span { display:block; height:100%; background:#7068b8; border-radius:6px; }
.gap { color:#93600b; }
.met { color:#197149; }
.major-breakdown small,.major-note { color:#617888; font-size:12px; line-height:1.5; }
</style>
