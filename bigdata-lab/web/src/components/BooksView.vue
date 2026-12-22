<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue';
import * as echarts from 'echarts';

const kw = ref(''), page = ref(1), size = 20;
const total = ref(0), items = ref([]);
const busy = ref(false), status = ref('');
const detail = ref(null), plot = ref(null);
let chart;
const resize = () => chart?.resize();

async function search(p = 1) {
  busy.value = true; status.value = '';
  try {
    const r = await fetch(`/api/books?kw=${encodeURIComponent(kw.value)}&page=${p}&size=${size}`);
    const data = await r.json();
    items.value = data.items; total.value = data.total; page.value = p;
    if (!data.items.length) status.value = '没有匹配的书目';
  } catch (e) { status.value = `查询失败：${e.message}`; }
  finally { busy.value = false; }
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
  } catch (e) { status.value = `详情加载失败：${e.message}`; }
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
    <p class="sub" style="margin:10px 0 0">共 {{ total.toLocaleString('en-US') }} 本 · 当前第 {{ page }} 页（每页 {{ size }} 条）</p>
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
  </div>
</template>
