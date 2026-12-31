<script setup>
import { ref, watch } from 'vue';

const props = defineProps({
  modelValue: { type: String, default: '' },
  placeholder: { type: String, default: '搜索书名 / 作者 / ISBN' },
  buttonLabel: { type: String, default: '搜索' },
});
const emit = defineEmits(['search']);
const q = ref(props.modelValue || '');
watch(() => props.modelValue, (v) => { q.value = v || ''; });

function submit() {
  emit('search', q.value.trim());
}
</script>

<template>
  <form class="u-search" role="search" @submit.prevent="submit">
    <span class="icon" aria-hidden="true">⌕</span>
    <input v-model="q" data-testid="search-input" type="search" :placeholder="placeholder"
           aria-label="搜索图书（书名 / 作者 / ISBN）" autocomplete="off" />
    <button type="submit" class="btn" data-testid="search-btn">{{ buttonLabel }}</button>
  </form>
</template>

<style scoped>
.u-search {
  display: flex; align-items: center; gap: 8px; width: 100%;
  background: #fffdf8; border: 1px solid var(--u-line, #e3d9c8);
  border-radius: 999px; padding: 6px 6px 6px 16px;
  box-shadow: 0 6px 20px rgba(60, 44, 28, .06);
}
.u-search:focus-within { border-color: #c8a58e; box-shadow: 0 0 0 3px rgba(154, 74, 49, .10); }
.icon { color: var(--u-muted, #7d7365); font-size: 18px; line-height: 1; }
input {
  flex: 1; min-width: 0; border: 0; outline: none; background: transparent;
  font: inherit; font-size: 14px; color: var(--u-ink, #241f1a); padding: 6px 0;
}
input::placeholder { color: #a39887; }
.btn {
  border: 0; cursor: pointer; border-radius: 999px; padding: 8px 18px;
  background: var(--u-accent, #9a4a31); color: #fff9f0; font: inherit; font-size: 13px;
  white-space: nowrap; transition: background .15s;
}
.btn:hover { background: var(--u-accent-dark, #7a3521); }
</style>
