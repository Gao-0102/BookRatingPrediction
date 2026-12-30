<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue';
import * as echarts from 'echarts';
import { auth, postEvent } from '../store/auth.js';

const kw = ref(''), page = ref(1), size = 20;
const total = ref(0), items = ref([]);
const busy = ref(false), status = ref('');
const detail = ref(null), plot = ref(null);
// P4-6 行为交互状态（真实后端状态，不以本地模拟代替）
const myState = ref(null);           // {favorite_active, current_rating}
const ratingInput = ref(5), acting = ref(false), actMsg = ref('');
const searchTaskId = ref('');        // 最近一次 search 触发的推荐任务
let chart;
const resize = () => chart?.resize();

async function search(p = 1) {
  busy.value = true; status.value = '';
  try {
    const r = await fetch(`/api/books?kw=${encodeURIComponent(kw.value)}&page=${p}&size=${size}`);
    const data = await r.json();
    items.value = data.items; total.value = data.total; page.value = p;
    if (!data.items.length) status.value = '没有匹配的书目';
    // P4-6：用户主动提交搜索 → 后端 search 行为事件（身份取自会话；无匹配仅计数）
    if (auth.user && kw.value.trim()) {
      const resp = await postEvent('search', { query: kw.value.trim() });
      if (resp?.task_request_id) searchTaskId.value = resp.task_request_id;
    }
  } catch (e) { status.value = `查询失败：${e.message}`; }
  finally { busy.value = false; }
}

async function loadMyState(bid) {
  myState.value = null;
  if (!auth.user || !bid) return;
  try {
    const r = await fetch(`/api/me/book-state/${bid}`);
    if (r.ok) myState.value = await r.json();
  } catch {}
}

async function open(isbn) {
  detail.value = null;
  try {
    detail.value = await fetch(`/api/books/${isbn}`).then(r => r.json());
    await nextTick();
    chart ??= echarts.init(plot.value);
    const d = detail.value.distribution;
    chart.setOption({
      animation: false, tooltip: {},
      grid: { left: 50, right: 14, top: 26, bottom: 30 },
      xAxis: { type: 'category', name: '评分', data: d.map(x => x.rating) },
      yAxis: { type: 'value' },
      series: [{ type: 'bar', data: d.map(x => x.cnt), color: '#16337f' }],
    });
    // P4-6：浏览图书详情 → view 行为事件 + 读取本人当前收藏/评分状态
    if (detail.value.bx_book_id) {
      loadMyState(detail.value.bx_book_id);
      if (auth.user) postEvent('view', { bookId: detail.value.bx_book_id });
    }
  } catch (e) { status.value = `详情加载失败：${e.message}`; }
}

// P4-6：提交评分（1–10，重复/修改由后端状态型兴趣机制保证正确性）
async function submitRating() {
  const bid = detail.value?.bx_book_id;
  if (!auth.user || !bid || acting.value) return;
  acting.value = true; actMsg.value = '';
  const resp = await postEvent('rating', { bookId: bid, rating: ratingInput.value });
  acting.value = false;
  if (resp === null) { actMsg.value = '提交失败（请重新登录后重试）'; return; }
  if (resp?.note?.includes('同分') || resp?.duplicate) actMsg.value = '该评分已生效（重复提交不重复累计）';
  else actMsg.value = resp?.accepted ? '评分已提交，推荐将在后台更新' : (resp?.detail || '提交失败');
  await loadMyState(bid);
}

// P4-6：收藏 / 取消收藏（后端状态型幂等，重复操作自动 no-op）
async function toggleFavorite() {
  const bid = detail.value?.bx_book_id;
  if (!auth.user || !bid || acting.value) return;
  acting.value = true; actMsg.value = '';
  const type = myState.value?.favorite_active ? 'unfavorite' : 'favorite';
  const resp = await postEvent(type, { bookId: bid });
  acting.value = false;
  if (resp === null) { actMsg.value = '操作失败（请重新登录后重试）'; return; }
  actMsg.value = resp?.accepted ? (type === 'favorite' ? '已收藏' : '已取消收藏') : (resp?.detail || '操作失败');
  await loadMyState(bid);
}

onMounted(() => { search(); window.addEventListener('resize', resize); });
onBeforeUnmount(() => { window.removeEventListener('resize', resize); chart?.dispose(); });
</script>

<template>
  <div class="card">
    <div style="display:flex;gap:10px;flex-wrap:wrap">
      <input v-model="kw" placeholder="按书名 / 作者 / ISBN 检索（留空看全部，按评分人数排序）"
             style="flex:1;min-width:240px" @keyup.enter="search(1)" />
      <button class="act" :disabled="busy" @click="search(1)">{{ busy ? '查询中…' : '检索' }}</button>
    </div>
    <p class="sub" style="margin:10px 0 0">
      共 {{ total.toLocaleString('en-US') }} 本 · 当前第 {{ page }} 页（每页 {{ size }} 条）
      <span v-if="auth.user && searchTaskId" class="badge" style="margin-left:8px">
        搜索行为已记录 · 推荐任务 {{ searchTaskId }}
      </span>
      <span v-else-if="!auth.user" class="status" style="margin-left:8px">
        登录后搜索行为将用于个性化推荐
      </span>
    </p>
  </div>

  <div class="card">
    <table>
      <thead><tr><th>ISBN</th><th>书名</th><th>作者</th><th class="num">出版年</th><th class="num">评分人数</th><th class="num">均分</th><th></th></tr></thead>
      <tbody>
        <tr v-for="b in items" :key="b.isbn">
          <td>{{ b.isbn }}</td>
          <td>{{ b.title?.slice(0, 60) }}</td>
          <td>{{ b.author?.slice(0, 28) }}</td>
          <td class="num">{{ b.pub_year ?? '—' }}</td>
          <td class="num">{{ b.rating_cnt ?? 0 }}</td>
          <td class="num">{{ b.avg_rating ? Number(b.avg_rating).toFixed(2) : '—' }}</td>
          <td><button class="act" style="padding:4px 12px" @click="open(b.isbn)">画像</button></td>
        </tr>
      </tbody>
    </table>
    <p v-if="status" class="status">{{ status }}</p>
    <div style="display:flex;gap:10px;justify-content:center;margin-top:14px">
      <button class="act" style="background:#5a6a8a" :disabled="page <= 1" @click="search(page - 1)">上一页</button>
      <button class="act" style="background:#5a6a8a" :disabled="page * size >= total" @click="search(page + 1)">下一页</button>
    </div>
  </div>

  <div v-if="detail" class="card">
    <h2>图书画像 · {{ detail.book.title }}</h2>
    <p class="sub">{{ detail.book.author }} · {{ detail.book.publisher }} · {{ detail.book.pub_year ?? '出版年缺失（已置空）' }} · ISBN {{ detail.book.isbn }}</p>
    <div class="grid g2">
      <div>
        <p class="sub">BX 平台表现：{{ detail.book.rating_cnt ?? 0 }} 人评分，均分 {{ detail.book.avg_rating ? Number(detail.book.avg_rating).toFixed(2) : '—' }}</p>
        <div ref="plot" class="plot-sm"></div>
      </div>
      <div>
        <p class="sub" style="margin-top:0">Open Library 富化（元数据增强）</p>
        <table v-if="detail.ol_enriched">
          <tbody>
            <tr><th>主题</th><td>{{ detail.ol_enriched.subjects || '—' }}</td></tr>
            <tr><th>语种 / 页数</th><td>{{ detail.ol_enriched.language || '—' }} / {{ detail.ol_enriched.pages_median ?? '—' }}</td></tr>
            <tr><th>首版年份</th><td>{{ detail.ol_enriched.first_publish_year ?? '—' }}</td></tr>
            <tr><th>OL 均分 / 人数</th><td>{{ detail.ol_enriched.average_rating ?? '—' }} / {{ detail.ol_enriched.ratings_count ?? '—' }}</td></tr>
          </tbody>
        </table>
        <p v-else class="status">该书未被 Open Library 采集覆盖（采集规模 2,443 条，覆盖部分建模书目）</p>
      </div>
    </div>

    <!-- P4-6：登录用户行为区（评分 1–10 / 收藏），状态来自后端真实数据 -->
    <div v-if="detail.bx_book_id" style="margin-top:14px;padding-top:12px;border-top:1px dashed var(--line)">
      <template v-if="auth.user">
        <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
          <label>我的评分：</label>
          <select v-model.number="ratingInput" style="width:90px">
            <option v-for="r in 10" :key="r" :value="r">{{ r }}</option>
          </select>
          <button class="act" :disabled="acting" @click="submitRating">提交评分</button>
          <button class="act" :style="{background: myState?.favorite_active ? '#8a3b1d' : 'var(--brand)'}"
                  :disabled="acting" @click="toggleFavorite">
            {{ myState?.favorite_active ? '取消收藏' : '收藏' }}
          </button>
          <span class="badge" v-if="myState?.current_rating">当前有效评分 {{ myState.current_rating }}</span>
          <span class="badge" v-if="myState?.favorite_active">已收藏</span>
        </div>
        <p v-if="actMsg" class="act-msg" style="margin:8px 0 0">{{ actMsg }}</p>
        <p class="sub" style="margin:6px 0 0">重复评分/收藏由后端状态型兴趣机制幂等处理，不会重复累计兴趣权重</p>
      </template>
      <p v-else class="status">登录后可评分 / 收藏本书（行为将驱动个性化推荐更新）</p>
    </div>
  </div>
</template>
