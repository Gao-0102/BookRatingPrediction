<script setup>
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import StageShell from './StageShell.vue';

const route = useRoute();
const kw = computed(() => (typeof route.query.kw === 'string' ? route.query.kw.trim() : ''));
</script>

<template>
  <StageShell
    title="图书库"
    eyebrow="阶段 B · 框架页（阶段 C 接入检索）"
    summary="按书名、作者、ISBN 检索平台真实书目，支持分页浏览并进入独立图书详情页。"
    api-hint="GET /api/books?kw=&page=&size=（现有接口，阶段 C 接入）"
    :planned="[
      '关键词检索（书名 / 作者 / ISBN）与分页浏览（每页 20 条）',
      '图书封面排版占位卡片、书名、作者、出版年、评分人数与均分',
      '来源标识（Book-Crossing 书目）与进入图书详情页',
      '详情页接入评分（1–10）、收藏 / 取消收藏、浏览行为事件',
    ]"
    boundary="当前为阶段 B 框架页：首页搜索入口已把关键词带到本页，但检索列表与详情交互将在阶段 C 接入现有接口。平台书目数据本身真实存在（270,930 本），本页不展示任何模拟书目，也不伪造排序 / 筛选 / 简介 / 封面。"
  >
    <div v-if="kw" class="kw-box" data-testid="library-kw">
      <span class="k">已接收搜索关键词</span>
      <q class="q">{{ kw }}</q>
    </div>
    <p v-else class="hint">尚未输入关键词；阶段 C 将在本页提供检索框、分页与图书卡片网格。</p>
  </StageShell>
</template>

<style scoped>
.kw-box { display: flex; align-items: center; gap: 10px; background: var(--u-paper-2, #fbf6ec); border: 1px solid var(--u-line-soft, #eee6d8); border-radius: 10px; padding: 10px 14px; }
.k { font-size: 12px; color: var(--u-muted, #7d7365); }
.q { font-size: 14px; font-weight: 600; color: var(--u-accent-dark, #7a3521); }
.hint { margin: 0; font-size: 13px; color: var(--u-muted, #7d7365); }
</style>
