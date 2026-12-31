<script setup>
import { computed } from 'vue';
import BookCover from './BookCover.vue';
import SourceTag from './SourceTag.vue';
import { fmtAvg, fmtCount } from '../format.js';

const props = defineProps({
  book: { type: Object, required: true },
});

const to = computed(() => `/books/${encodeURIComponent(props.book.isbn || '')}`);
const avg = computed(() => fmtAvg(props.book.avg_rating));
const cnt = computed(() => Number(props.book.rating_cnt || 0));
</script>

<template>
  <article class="u-book-card" data-testid="book-card">
    <router-link :to="to" class="card-link" :aria-label="`查看《${book.title || '未命名图书'}》详情`">
      <BookCover :title="book.title" :author="book.author" :isbn="book.isbn" size="md" />
      <div class="info">
        <h3 class="title" data-testid="book-title">{{ book.title || '未命名图书' }}</h3>
        <p class="author">{{ book.author || '作者未知' }}</p>
        <p class="meta">
          <span class="rating">★ {{ avg }}</span>
          <span v-if="cnt" class="cnt">{{ fmtCount(cnt) }} 人评分</span>
          <span v-if="book.pub_year" class="year">{{ book.pub_year }}</span>
        </p>
        <SourceTag source="bookcrossing" />
      </div>
    </router-link>
  </article>
</template>

<style scoped>
.u-book-card {
  background: var(--u-paper, #fffdf8); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 12px; overflow: hidden;
  transition: transform .16s ease, box-shadow .16s ease, border-color .16s ease;
}
.u-book-card:hover { transform: translateY(-3px); box-shadow: var(--u-shadow, 0 10px 30px rgba(60, 44, 28, .07)); border-color: var(--u-line, #e3d9c8); }
.card-link { display: flex; flex-direction: column; height: 100%; text-decoration: none; color: inherit; padding: 12px; gap: 10px; }
.info { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.title {
  margin: 0; font-size: 14px; font-weight: 600; line-height: 1.4; color: var(--u-ink, #241f1a);
  font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.author { margin: 0; font-size: 12px; color: var(--u-muted, #7d7365); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.meta { margin: 2px 0 4px; display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px; font-size: 12px; }
.rating { color: var(--u-gold, #b08133); font-weight: 700; }
.cnt, .year { color: var(--u-muted, #7d7365); }
</style>
