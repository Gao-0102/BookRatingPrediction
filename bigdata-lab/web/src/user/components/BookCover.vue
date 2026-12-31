<script setup>
import { computed } from 'vue';

const props = defineProps({
  title: { type: String, default: '' },
  author: { type: String, default: '' },
  isbn: { type: String, default: '' },
  size: { type: String, default: 'md' }, // sm | md | lg
});

// 平台暂无封面图字段：用书名/ISBN 生成确定性配色 + 排版封面，
// 不伪造外部图片；aria-label 明确标注为排版封面。
const PALETTE = [
  ['#8c3b2a', '#5e2418'],
  ['#3f5d4c', '#263c30'],
  ['#5a4a7a', '#382c52'],
  ['#8a6a2f', '#5f4518'],
  ['#2f5a6b', '#1d3c49'],
  ['#7a3f51', '#512532'],
  ['#4a5a3f', '#2d3926'],
  ['#6b4e3d', '#443023'],
];

const seed = computed(() => `${props.isbn || ''}|${props.title || ''}`);
const hash = computed(() => {
  let h = 0;
  for (let i = 0; i < seed.value.length; i++) h = (h * 31 + seed.value.charCodeAt(i)) >>> 0;
  return h;
});
const colors = computed(() => PALETTE[hash.value % PALETTE.length]);
const displayTitle = computed(() => (props.title || '未命名图书').trim());
const displayAuthor = computed(() => (props.author || '作者未知').trim());
</script>

<template>
  <div class="u-cover" :class="`size-${size}`"
       :style="{ background: `linear-gradient(150deg, ${colors[0]}, ${colors[1]})` }"
       role="img" :aria-label="`《${displayTitle}》排版封面（平台暂无封面图数据）`"
       title="平台暂无封面图字段，使用排版封面">
    <span class="spine"></span>
    <span class="title">{{ displayTitle }}</span>
    <span class="author">{{ displayAuthor }}</span>
  </div>
</template>

<style scoped>
.u-cover {
  position: relative; box-sizing: border-box;
  width: 100%; aspect-ratio: 3 / 4.3;
  border-radius: 4px 8px 8px 4px;
  color: #fff8ec;
  display: flex; flex-direction: column; justify-content: space-between;
  padding: 14px 12px 12px 18px;
  overflow: hidden; text-align: left;
  box-shadow: 0 8px 18px rgba(45, 32, 20, .18), inset 0 0 0 1px rgba(255, 250, 240, .12);
}
.u-cover::after {
  content: ''; position: absolute; inset: 0;
  background: linear-gradient(120deg, rgba(255, 255, 255, .10), transparent 45%);
  pointer-events: none;
}
.spine {
  position: absolute; left: 0; top: 0; bottom: 0; width: 7px;
  background: linear-gradient(90deg, rgba(0, 0, 0, .32), rgba(255, 255, 255, .08));
}
.title {
  font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif;
  font-weight: 700; line-height: 1.3; letter-spacing: .2px;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden;
  word-break: break-word;
}
.author { font-size: 11px; opacity: .82; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.size-sm { padding: 9px 8px 7px 12px; border-radius: 3px 6px 6px 3px; }
.size-sm .title { font-size: 11px; -webkit-line-clamp: 2; }
.size-sm .author { font-size: 9px; }
.size-sm .spine { width: 5px; }
.size-md .title { font-size: 14px; }
.size-md .author { font-size: 11px; }
.size-lg { padding: 22px 18px 16px 26px; border-radius: 5px 10px 10px 5px; }
.size-lg .title { font-size: 22px; -webkit-line-clamp: 4; }
.size-lg .author { font-size: 13px; }
.size-lg .spine { width: 10px; }
</style>
