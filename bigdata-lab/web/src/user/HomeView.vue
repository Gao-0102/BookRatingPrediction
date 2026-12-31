<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import { auth } from '../store/auth.js';
import { EVENT_LABEL, fmtCount, fmtAvg, reasonLabel } from './format.js';
import BookCard from './components/BookCard.vue';
import BookCover from './components/BookCover.vue';
import SearchBox from './components/SearchBox.vue';
import StateBlock from './components/StateBlock.vue';

const router = useRouter();

// ---------- 公共真实数据：书目与汇总（/api/books、/api/summary） ----------
const books = ref([]), booksTotal = ref(0), booksState = ref('loading'), booksError = ref('');
const summary = ref(null);

async function loadBooks() {
  booksState.value = 'loading'; booksError.value = '';
  try {
    const r = await fetch('/api/books?page=1&size=8');
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    books.value = d.items || [];
    booksTotal.value = d.total || 0;
    booksState.value = books.value.length ? 'ok' : 'empty';
  } catch (e) {
    booksState.value = 'error';
    booksError.value = e.message || '网络错误';
  }
}

async function loadSummary() {
  try {
    const r = await fetch('/api/summary');
    if (r.ok) summary.value = await r.json();
  } catch { /* 汇总仅作展示辅助，失败不阻塞页面 */ }
}

// ---------- 登录用户真实数据：推荐摘要与兴趣 ----------
const recBatch = ref(null), recItems = ref([]), recState = ref('idle'), recError = ref('');
const interest = ref(null), interestState = ref('idle'), interestError = ref('');

async function loadRecs() {
  recState.value = 'loading'; recError.value = '';
  try {
    const r = await fetch('/api/me/recommendations?top_k=3');
    if (r.status === 404) { recBatch.value = null; recItems.value = []; recState.value = 'empty'; return; }
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    recBatch.value = d;
    recItems.value = d.items || [];
    recState.value = recItems.value.length ? 'ok' : 'empty';
  } catch (e) {
    recState.value = 'error';
    recError.value = e.message || '网络错误';
  }
}

async function loadInterest() {
  interestState.value = 'loading'; interestError.value = '';
  try {
    const r = await fetch('/api/me/interest');
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const d = await r.json();
    interest.value = d;
    const ti = d.top_interest;
    const hasTi = ti && typeof ti === 'object' && ti !== null;
    interestState.value = (d.state_version > 0 || hasTi) ? 'ok' : 'empty';
  } catch (e) {
    interestState.value = 'error';
    interestError.value = e.message || '网络错误';
  }
}

const counters = computed(() => {
  const c = interest.value?.top_interest?.counters;
  if (!c || typeof c !== 'object') return [];
  return Object.entries(c).filter(([, v]) => Number(v) > 0)
    .map(([k, v]) => ({ key: k, label: EVENT_LABEL[k] || k, value: Number(v) }));
});
const lastSearch = computed(() => {
  const ls = interest.value?.top_interest?.last_search;
  if (!ls) return '';
  if (typeof ls === 'string') return ls;
  if (typeof ls === 'object') return ls.query || ls.query_text || '';
  return '';
});

// 先读兴趣：新用户无任何行为时不可能存在推荐批次，直接给出空态，
// 避免无意义的 /api/me/recommendations 404 请求；有行为时再读取真实推荐批次。
async function loadPersonal() {
  await loadInterest();
  if (interestState.value === 'empty') {
    recBatch.value = null; recItems.value = []; recState.value = 'empty'; recError.value = '';
  } else {
    await loadRecs();
  }
}

const userKey = computed(() => (auth.user ? String(auth.user.platform_user_id) : ''));
watch(userKey, (key) => {
  if (key) loadPersonal();
  else {
    recBatch.value = null; recItems.value = []; recState.value = 'idle'; recError.value = '';
    interest.value = null; interestState.value = 'idle'; interestError.value = '';
  }
}, { immediate: true });

const guestSummary = computed(() => {
  const s = summary.value || {};
  return [
    { label: '清洗书目（收录）', value: fmtCount(s.books) },
    { label: '显式评分记录', value: fmtCount(s.ratings) },
    { label: 'Open Library 富化条目', value: fmtCount(s.ol_books) },
  ];
});

function onSearch(kw) {
  router.push({ path: '/library', query: kw ? { kw } : {} });
}

onMounted(() => { loadBooks(); loadSummary(); });
</script>

<template>
  <div class="home">
    <!-- ================= 未登录首页 ================= -->
    <template v-if="!auth.user">
      <section class="hero hero-guest">
        <div class="hero-copy">
          <p class="eyebrow">BOOKWISE · 图书发现与个性化推荐</p>
          <h1>在 {{ fmtCount(booksTotal) }} 册书目中，找到下一本值得读的书</h1>
          <p class="lead">
            基于 Book-Crossing 开放图书评分、Open Library 富化信息与你的真实行为，
            提供书目检索、个性化推荐与智能预测。先登录或注册，让每一次浏览、评分与收藏都成为推荐依据。
          </p>
          <div class="search-wrap">
            <SearchBox @search="onSearch" />
          </div>
          <div class="hero-actions">
            <router-link to="/login" class="btn-primary" data-testid="home-login">登录</router-link>
            <router-link to="/register" class="btn-secondary" data-testid="home-register">注册账号</router-link>
          </div>
        </div>
        <div class="hero-stats" aria-label="平台真实数据规模">
          <div v-for="s in guestSummary" :key="s.label" class="stat-row">
            <span>{{ s.label }}</span>
            <b>{{ s.value }}</b>
          </div>
          <p class="stat-note">数据来自平台数据库实时统计（/api/summary），未登录可浏览公开书目。</p>
        </div>
      </section>

      <section class="features">
        <article class="feature">
          <h2>真实书目检索</h2>
          <p>按书名、作者或 ISBN 检索平台真实书目，查看出版信息、评分人数、均分与评分分布，不展示任何模拟图书。</p>
        </article>
        <article class="feature">
          <h2>行为驱动的个性化推荐</h2>
          <p>你的浏览、评分、收藏与搜索行为进入平台推荐闭环，由后台 Worker 异步生成推荐批次，并如实标注个性化来源与热门回退。</p>
        </article>
        <article class="feature">
          <h2>智能预测</h2>
          <p>区分「图书口碑预测」与「我的个人评分预测」两个任务：仅基于已验收的真实模型资产，在线推理未开放时如实说明能力边界。</p>
        </article>
      </section>
    </template>

    <!-- ================= 已登录首页 ================= -->
    <template v-else>
      <section class="hero hero-user">
        <div class="hero-copy">
          <p class="eyebrow">欢迎回来</p>
          <h1>你好，{{ auth.user.display_name || auth.user.username }}</h1>
          <p class="lead">从你的真实浏览、评分与收藏出发，继续发现下一本书。</p>
          <div class="search-wrap">
            <SearchBox @search="onSearch" />
          </div>
        </div>
      </section>

      <!-- 推荐摘要 -->
      <section class="section">
        <div class="section-head">
          <div>
            <h2>为你推荐</h2>
            <p class="section-sub">来自你的真实行为批次；<span class="tag good">语义兴趣推荐</span> 为个性化结果，<span class="tag warn">热门回退</span> 为候选不足时的兜底（非个性化）。</p>
          </div>
          <router-link to="/recommend" class="more">查看全部 →</router-link>
        </div>

        <StateBlock v-if="recState === 'loading'" kind="loading" title="正在读取推荐批次…" />
        <StateBlock v-else-if="recState === 'error'" kind="error" title="推荐加载失败"
                    :text="`请求 /api/me/recommendations 失败：${recError}`"
                    action-label="重试" @action="loadRecs" />
        <StateBlock v-else-if="recState === 'empty'" kind="empty" data-testid="rec-empty"
                    title="暂无个性化推荐批次"
                    text="浏览、收藏、评分或搜索图书后，系统会自动登记推荐任务并由 Worker 在后台异步生成；完成后这里会显示真实推荐结果。"
                    action-label="去图书库看看" @action="router.push('/library')" />
        <template v-else-if="recState === 'ok'">
          <div class="rec-grid">
            <component :is="it.isbn ? 'router-link' : 'div'"
                       v-for="it in recItems" :key="it.rank || it.bx_book_id"
                       :to="it.isbn ? `/books/${encodeURIComponent(it.isbn)}` : undefined"
                       class="rec-card" data-testid="rec-card">
              <BookCover :title="it.title" :author="it.author" :isbn="it.isbn || it.bx_book_id" size="sm" />
              <div class="rec-info">
                <span class="rec-rank">No.{{ it.rank }}</span>
                <h3>{{ it.title || it.isbn || `图书 ${it.bx_book_id}` }}</h3>
                <p class="rec-author">{{ it.author || '作者未知' }}</p>
                <p class="rec-reason">
                  <span class="tag" :class="it.reason_code === 'popular_fallback' ? 'warn' : 'good'">
                    {{ reasonLabel(it.reason_code) }}
                  </span>
                  <span>{{ it.reason_text || '—' }}</span>
                </p>
              </div>
            </component>
          </div>
          <p v-if="recBatch" class="batch-note">
            批次 {{ recBatch.batch_id }} · 模型 {{ recBatch.model_id }} v{{ recBatch.model_version }}
          </p>
        </template>
      </section>

      <div class="two-col">
        <!-- 兴趣状态 -->
        <section class="section panel">
          <div class="section-head">
            <div>
              <h2>我的兴趣状态</h2>
              <p class="section-sub">来自行为聚合表（t_user_interest），不含初始偏好设置。</p>
            </div>
            <router-link to="/my-books?tab=interests" class="more">我的兴趣 →</router-link>
          </div>
          <StateBlock v-if="interestState === 'loading'" kind="loading" title="正在读取兴趣状态…" />
          <StateBlock v-else-if="interestState === 'error'" kind="error" title="兴趣状态加载失败"
                      :text="`请求 /api/me/interest 失败：${interestError}`"
                      action-label="重试" @action="loadInterest" />
          <StateBlock v-else-if="interestState === 'empty'" kind="empty" data-testid="interest-empty"
                      title="尚无行为兴趣"
                      text="浏览、收藏、评分或搜索图书后，平台会自动聚合你的兴趣状态。" />
          <div v-else class="interest-body">
            <div class="interest-line">
              <span class="k">状态版本</span><span class="v">v{{ interest.state_version }}</span>
              <span class="k">画像状态</span><span class="v">{{ interest.profile_status || '—' }}</span>
            </div>
            <div v-if="counters.length" class="chips">
              <span v-for="c in counters" :key="c.key" class="chip">{{ c.label }} {{ c.value }}</span>
            </div>
            <p v-if="lastSearch" class="last-search">最近搜索：<q>{{ lastSearch }}</q></p>
            <p v-else class="muted-note">暂无最近搜索记录。</p>
          </div>
        </section>

        <!-- 智能预测入口 -->
        <section class="section panel">
          <div class="section-head">
            <div>
              <h2>智能预测</h2>
              <p class="section-sub">两个独立任务：书级口碑预测 ≠ 个人评分预测。</p>
            </div>
          </div>
          <div class="predict-links">
            <router-link to="/predict/reputation" class="predict-link">
              <b>图书口碑预测</b>
              <span>预测一本书的整体口碑水平（不代表你对它的个人评分）</span>
              <em>在线推理暂未开放 · 查看能力说明</em>
            </router-link>
            <router-link to="/predict/personal" class="predict-link">
              <b>我的个人评分预测</b>
              <span>预测你可能给某本书打多少分</span>
              <em>当前模型域不含平台用户 · 查看适用性说明</em>
            </router-link>
          </div>
        </section>
      </div>

      <!-- 最近活动（真实缺口） -->
      <section class="section">
        <div class="section-head">
          <div>
            <h2>最近活动</h2>
            <p class="section-sub">最近浏览、最近评分与收藏。</p>
          </div>
        </div>
        <div data-testid="gap-recent">
          <StateBlock kind="gap" title="清单能力尚未接入（G2）"
                      text="后端目前仅支持按单本查询收藏 / 评分状态（GET /api/me/book-state/{bx_book_id}），尚未提供「最近浏览 / 我的评分 / 我的收藏」列表接口（阶段 A 缺口 G2）。本页不展示任何模拟活动记录。" />
        </div>
      </section>
    </template>

    <!-- ================= 公共：真实热门书目 ================= -->
    <section class="section books-section">
      <div class="section-head">
        <div>
          <h2>{{ auth.user ? '平台热门书目' : '从热门书目开始' }}</h2>
          <p class="section-sub">来自真实书目表（Book-Crossing 清洗书目），按评分人数降序；共 {{ fmtCount(booksTotal) }} 本可检索。</p>
        </div>
        <router-link to="/library" class="more">进入图书库 →</router-link>
      </div>
      <StateBlock v-if="booksState === 'loading'" kind="loading" title="正在加载书目…" />
      <StateBlock v-else-if="booksState === 'error'" kind="error" title="书目加载失败"
                  :text="`请求 /api/books 失败：${booksError}`" action-label="重试" @action="loadBooks" />
      <StateBlock v-else-if="booksState === 'empty'" kind="empty" title="暂无书目数据" />
      <div v-else class="book-grid">
        <BookCard v-for="b in books" :key="b.isbn" :book="b" />
      </div>
    </section>
  </div>
</template>

<style scoped>
.home { display: flex; flex-direction: column; gap: 30px; }
.hero {
  border-radius: 20px; padding: clamp(24px, 4vw, 42px);
  background:
    radial-gradient(600px 240px at 88% 0%, rgba(154, 74, 49, .10), transparent 65%),
    linear-gradient(135deg, #fffaf1, #f7ecdb);
  border: 1px solid var(--u-line, #e3d9c8);
  box-shadow: var(--u-shadow, 0 10px 30px rgba(60, 44, 28, .07));
}
.hero-guest { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(240px, .9fr); gap: 28px; align-items: end; }
.hero-user { padding-bottom: 30px; }
.eyebrow { margin: 0 0 8px; font-size: 12px; letter-spacing: .16em; color: var(--u-accent, #9a4a31); font-weight: 600; }
h1 {
  margin: 0; font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif;
  font-size: clamp(26px, 4.2vw, 40px); line-height: 1.25; letter-spacing: .2px; color: var(--u-ink, #241f1a);
}
.lead { margin: 12px 0 0; color: var(--u-ink-2, #4b443a); font-size: 14px; max-width: 640px; }
.search-wrap { margin-top: 20px; max-width: 620px; }
.hero-actions { display: flex; gap: 10px; margin-top: 16px; flex-wrap: wrap; }
.btn-primary, .btn-secondary {
  display: inline-flex; align-items: center; justify-content: center;
  padding: 9px 22px; border-radius: 999px; font-size: 14px; text-decoration: none;
  transition: all .15s; cursor: pointer; border: 1px solid transparent;
}
.btn-primary { background: var(--u-accent, #9a4a31); color: #fff9f0; }
.btn-primary:hover { background: var(--u-accent-dark, #7a3521); }
.btn-secondary { background: #fffdf8; color: var(--u-accent-dark, #7a3521); border-color: #d9bfae; }
.btn-secondary:hover { background: #fbf2e8; }
.hero-stats {
  display: flex; flex-direction: column; gap: 9px;
  background: rgba(255, 253, 248, .74); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 14px; padding: 16px 18px;
}
.hero-stats .stat-row {
  display: flex; justify-content: space-between; align-items: baseline; gap: 10px;
  padding-bottom: 8px; border-bottom: 1px dashed var(--u-line-soft, #eee6d8);
}
.hero-stats .stat-row span { font-size: 12px; color: var(--u-muted, #7d7365); }
.hero-stats b { font-family: Georgia, 'Times New Roman', serif; font-size: 21px; color: var(--u-accent-dark, #7a3521); line-height: 1.2; white-space: nowrap; }
.hero-stats .stat-note { margin: 0; font-size: 11px; color: var(--u-muted, #7d7365); line-height: 1.55; }

.features { display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px; }
.feature {
  background: var(--u-paper, #fffdf8); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 14px; padding: 20px;
}
.feature h2 { margin: 0 0 6px; font-size: 16px; font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif; }
.feature p { margin: 0; color: var(--u-muted, #7d7365); font-size: 13px; line-height: 1.7; }

.section { display: flex; flex-direction: column; gap: 14px; }
.section-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
.section-head h2 {
  margin: 0; font-size: 21px; font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif;
  color: var(--u-ink, #241f1a);
}
.section-sub { margin: 4px 0 0; color: var(--u-muted, #7d7365); font-size: 12.5px; }
.more { color: var(--u-accent, #9a4a31); text-decoration: none; font-size: 13px; white-space: nowrap; }
.more:hover { text-decoration: underline; }
.panel {
  background: var(--u-paper, #fffdf8); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 16px; padding: 20px;
}
.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }

.rec-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.rec-card {
  display: flex; gap: 12px; align-items: flex-start; padding: 12px;
  background: var(--u-paper, #fffdf8); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 14px; color: inherit; text-decoration: none; transition: border-color .15s, box-shadow .15s;
}
a.rec-card:hover { border-color: var(--u-line, #e3d9c8); box-shadow: var(--u-shadow, 0 10px 30px rgba(60, 44, 28, .07)); }
.rec-card :deep(.u-cover) { flex: 0 0 74px; width: 74px; }
.rec-info { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.rec-rank { font-size: 11px; color: var(--u-gold, #b08133); font-weight: 700; letter-spacing: .04em; }
.rec-info h3 { margin: 0; font-size: 14px; line-height: 1.35; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.rec-author { margin: 0; font-size: 12px; color: var(--u-muted, #7d7365); }
.rec-reason { margin: 4px 0 0; font-size: 12px; color: var(--u-ink-2, #4b443a); display: flex; flex-direction: column; gap: 3px; }
.tag {
  display: inline-flex; align-items: center; align-self: flex-start; padding: 1px 8px; border-radius: 999px;
  font-size: 11px; line-height: 1.7; border: 1px solid transparent;
}
.tag.good { background: var(--u-sage-soft, #e7efe9); color: var(--u-sage, #4f6f5e); border-color: #d0e0d5; }
.tag.warn { background: #fbf0dc; color: #8a5b1d; border-color: #eeddbf; }
.batch-note { margin: 0; font-size: 11.5px; color: var(--u-muted, #7d7365); }

.interest-body { display: flex; flex-direction: column; gap: 10px; font-size: 13px; }
.interest-line { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; }
.interest-line .k { color: var(--u-muted, #7d7365); font-size: 12px; }
.interest-line .v { font-weight: 600; margin-right: 8px; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chip { background: var(--u-accent-soft, #f3e4da); color: var(--u-accent-dark, #7a3521); border-radius: 999px; padding: 2px 10px; font-size: 12px; }
.last-search { margin: 0; color: var(--u-ink-2, #4b443a); font-size: 12.5px; }
.muted-note { margin: 0; color: var(--u-muted, #7d7365); font-size: 12.5px; }

.predict-links { display: flex; flex-direction: column; gap: 10px; }
.predict-link {
  display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: 12px;
  border: 1px solid var(--u-line-soft, #eee6d8); background: var(--u-paper-2, #fbf6ec);
  text-decoration: none; color: inherit; transition: border-color .15s;
}
.predict-link:hover { border-color: #cfbca4; }
.predict-link b { font-size: 14px; color: var(--u-ink, #241f1a); }
.predict-link span { font-size: 12.5px; color: var(--u-muted, #7d7365); }
.predict-link em { font-style: normal; font-size: 11.5px; color: #9a6a2f; margin-top: 2px; }

.book-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(168px, 1fr)); gap: 16px; }

@media (max-width: 900px) {
  .hero-guest { grid-template-columns: 1fr; }
  .features { grid-template-columns: 1fr; }
  .two-col { grid-template-columns: 1fr; }
  .rec-grid { grid-template-columns: 1fr; }
}
@media (max-width: 560px) {
  .hero-stats { padding: 12px 14px; }
  .book-grid { grid-template-columns: repeat(auto-fill, minmax(138px, 1fr)); gap: 12px; }
}
</style>
