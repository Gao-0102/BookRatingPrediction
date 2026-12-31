<script setup>
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import StageShell from './StageShell.vue';

const route = useRoute();
const isbn = computed(() => String(route.params.isbn || ''));
</script>

<template>
  <StageShell
    title="图书详情"
    eyebrow="阶段 B · 框架页（阶段 C 接入详情与行为）"
    summary="展示单本图书的完整信息、评分分布、来源标签，并提供评分与收藏操作。"
    api-hint="GET /api/books/{isbn} · GET /api/me/book-state/{bx_book_id} · POST /api/events"
    :planned="[
      '图书信息：书名、作者、ISBN、出版年、出版社、评分人数、均分、评分分布',
      'Open Library 富化字段（仅当接口 ol_enriched 非空时展示）与来源标识',
      '登录后：评分（1–10）、收藏 / 取消收藏、进入详情自动记录 view 行为',
      '未登录提示登录；简介 / 封面字段缺失时如实说明，不虚构',
    ]"
    boundary="当前为阶段 B 框架页。图书详情与用户行为操作将在阶段 C 接入现有接口；本页不会为缺失的简介或封面字段生成虚假内容。"
  >
    <p class="isbn" data-testid="book-isbn">当前图书标识（ISBN）：<code>{{ isbn || '—' }}</code></p>
  </StageShell>
</template>

<style scoped>
.isbn { margin: 0; font-size: 13px; color: var(--u-ink-2, #4b443a); }
.isbn code {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 13px;
  background: var(--u-paper-2, #fbf6ec); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 6px; padding: 2px 8px;
}
</style>
