<script setup lang="ts">
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'
import { splitAnswer } from '../domain'

const props = defineProps<{ text: string }>()
const markdown = new MarkdownIt({html: false, breaks: true}).disable('image')
const answer = computed(() => splitAnswer(props.text))
const body = computed(() => markdown.render(answer.value.body))
</script>

<template>
  <div class="markdown-answer" v-html="body"></div>
  <section v-if="answer.courses.length" aria-label="相关课程" class="answer-courses">
    <h4>相关课程</h4>
    <article v-for="(course, index) in answer.courses" :key="index" class="evidence-item">
      <strong>{{course.title}}</strong>
      <p v-if="course.details">{{course.details}}</p>
    </article>
  </section>
  <details v-if="answer.sources.length" class="request-info">
    <summary>展开官方来源（{{answer.sources.length}}）</summary>
    <ul><li v-for="source in answer.sources" :key="source">{{source}}</li></ul>
  </details>
</template>
