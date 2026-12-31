<script setup>
defineProps({
  kind: { type: String, default: 'empty' }, // loading | empty | error | gap | unauth
  title: { type: String, default: '' },
  text: { type: String, default: '' },
  actionLabel: { type: String, default: '' },
});
defineEmits(['action']);
</script>

<template>
  <div class="u-state" :class="`kind-${kind}`" role="status" :data-testid="`state-${kind}`">
    <span v-if="kind === 'loading'" class="spinner" aria-hidden="true"></span>
    <span v-else class="mark" aria-hidden="true"></span>
    <div class="body">
      <p v-if="title" class="title">{{ title }}</p>
      <p v-if="text" class="text">{{ text }}</p>
      <button v-if="actionLabel" type="button" class="act-btn" @click="$emit('action')">
        {{ actionLabel }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.u-state {
  display: flex; align-items: flex-start; gap: 10px;
  padding: 18px 20px; border-radius: 12px; border: 1px dashed var(--u-line, #e3d9c8);
  background: var(--u-paper-2, #fbf6ec); color: var(--u-ink-2, #4b443a);
  font-size: 13px; text-align: left;
}
.u-state .body { min-width: 0; }
.u-state .title { margin: 0; font-weight: 600; font-size: 14px; color: var(--u-ink, #241f1a); }
.u-state .text { margin: 4px 0 0; color: var(--u-muted, #7d7365); line-height: 1.65; }
.u-state.kind-error { border-style: solid; border-color: #ecd0c8; background: #fbf1ed; }
.u-state.kind-error .title { color: #8f2f1e; }
.u-state.kind-gap { border-style: solid; border-color: #eadfc9; background: #faf5e9; }
.u-state.kind-empty { border-style: solid; border-color: var(--u-line-soft, #eee6d8); background: var(--u-paper, #fffdf8); }
.u-state.kind-unauth { border-style: solid; border-color: #e4d5c5; background: #fdf8f0; }
.mark {
  flex: 0 0 8px; width: 8px; height: 8px; margin-top: 7px; border-radius: 50%;
  background: var(--u-gold, #b08133);
}
.kind-empty .mark { background: #c9bda8; }
.kind-error .mark { background: #b5442f; }
.kind-gap .mark { background: #b08133; }
.kind-unauth .mark { background: #9a4a31; }
.spinner {
  flex: 0 0 14px; width: 14px; height: 14px; margin-top: 3px; border-radius: 50%;
  border: 2px solid var(--u-line, #e3d9c8); border-top-color: var(--u-accent, #9a4a31);
  animation: u-spin .8s linear infinite;
}
@keyframes u-spin { to { transform: rotate(360deg); } }
.act-btn {
  margin-top: 10px; padding: 6px 14px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--u-accent, #9a4a31); background: var(--u-paper, #fff);
  color: var(--u-accent-dark, #7a3521); font: inherit; font-size: 12px;
}
.act-btn:hover { background: var(--u-accent-soft, #f3e4da); }
</style>
