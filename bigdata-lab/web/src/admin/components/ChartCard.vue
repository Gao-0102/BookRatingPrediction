<!-- P4-Admin-3 统一图表卡片：标题 + 指标说明 + 数据时点 + 加载/错误/空态三态 -->
<script setup>
defineProps({
  title: { type: String, required: true },
  note: { type: String, default: '' },        // 指标定义/口径说明（必须写明口径）
  time: { type: String, default: '' },        // 统计时间范围 / 数据生成时间
  loading: { type: Boolean, default: false },
  error: { type: String, default: '' },
  empty: { type: Boolean, default: false },
  emptyText: { type: String, default: '暂无数据（接口返回空结果）' },
});
defineEmits(['retry']);
</script>

<template>
  <section class="card chart-card">
    <header class="cc-head">
      <h3 class="cc-title">{{ title }}</h3>
      <p v-if="note" class="cc-note">{{ note }}</p>
      <p v-if="time" class="cc-time">{{ time }}</p>
    </header>
    <div v-if="error" class="cc-state err">
      <span>{{ error }}</span>
      <button class="act small" @click="$emit('retry')">重试</button>
    </div>
    <div v-else-if="loading" class="cc-state">图表加载中…</div>
    <div v-else-if="empty" class="cc-state">{{ emptyText }}</div>
    <div v-else class="cc-body"><slot /></div>
    <footer v-if="$slots.footer" class="cc-foot"><slot name="footer" /></footer>
  </section>
</template>

<style scoped>
.chart-card { margin-bottom: 18px; }
.cc-head { margin-bottom: 10px; }
.cc-title { margin: 0 0 3px; font-size: 16px; color: #172033; }
.cc-note { margin: 0; color: #67748e; font-size: 13px; }
.cc-time { margin: 3px 0 0; color: #8a97ab; font-size: 12px; }
.cc-state { padding: 36px 12px; text-align: center; color: #67748e; font-size: 13px; background: #f8fafd; border: 1px dashed #d6deea; border-radius: 8px; }
.cc-state.err { color: #b4231d; background: #fff5f4; border-color: #f3c9c6; display: flex; gap: 12px; align-items: center; justify-content: center; flex-wrap: wrap; }
.cc-body { min-width: 0; }
.cc-foot { margin-top: 8px; color: #67748e; font-size: 12px; border-top: 1px dashed var(--line); padding-top: 8px; }
.act.small { padding: 4px 12px; font-size: 13px; }
</style>
