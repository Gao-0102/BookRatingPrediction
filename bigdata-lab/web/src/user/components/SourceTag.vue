<script setup>
import { computed } from 'vue';

const props = defineProps({
  source: { type: String, default: 'bookcrossing' }, // bookcrossing | openlibrary | platform
});

const LABEL = {
  bookcrossing: 'Book-Crossing 书目',
  openlibrary: 'Open Library 富化',
  platform: '平台行为数据',
};
const label = computed(() => LABEL[props.source] || props.source);
const tone = computed(() => (props.source === 'openlibrary' ? 'ol' : props.source === 'platform' ? 'pf' : 'bx'));
</script>

<template>
  <span class="u-source" :class="tone">{{ label }}</span>
</template>

<style scoped>
.u-source {
  display: inline-flex; align-items: center; gap: 4px;
  padding: 1px 8px; border-radius: 999px; font-size: 11px; line-height: 1.6;
  border: 1px solid transparent; white-space: nowrap;
}
.u-source::before { content: ''; width: 5px; height: 5px; border-radius: 50%; background: currentColor; opacity: .7; }
.u-source.bx { background: #f6ecdf; color: #8a5a35; border-color: #ead8c3; }
.u-source.ol { background: #e8f0ea; color: #436654; border-color: #d0e0d5; }
.u-source.pf { background: #ece9f4; color: #5a4a7a; border-color: #dbd5e8; }
</style>
