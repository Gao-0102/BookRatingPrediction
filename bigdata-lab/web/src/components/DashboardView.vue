<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue';
import * as echarts from 'echarts';

const summary = ref(null), dist = ref([]), etl = ref([]);
const status = ref('正在加载…'), plot = ref(null);
let chart;
const resize = () => chart?.resize();

async function load() {
  try {
    const [s, d, e] = await Promise.all([
      fetch('/api/summary').then(r => r.json()),
      fetch('/api/ratings/distribution').then(r => r.json()),
      fetch('/api/etl/metrics').then(r => r.json()),
    ]);
    summary.value = s; dist.value = d;
    etl.value = e.filter(x => x.stage === 'bx_raw2clean' || x.stage === 'ol_raw2clean');
    status.value = '';
    await nextTick();
    chart ??= echarts.init(plot.value);
    chart.setOption({
      animation: false, tooltip: { trigger: 'axis' },
      grid: { left: 60, right: 20, top: 30, bottom: 35 },
      xAxis: { type: 'category', name: '评分', data: d.map(x => x.rating) },
      yAxis: { type: 'value', name: '条数' },
      series: [{ name: '评分数', type: 'bar', data: d.map(x => x.cnt),
                 color: '#1d4ed8', label: { show: true, position: 'top', fontSize: 10 } }],
    });
  } catch (e) { status.value = `加载失败：${e.message}`; }
}
onMounted(() => { load(); window.addEventListener('resize', resize); });
onBeforeUnmount(() => { window.removeEventListener('resize', resize); chart?.dispose(); });

const cards = [
  ['ratings', '显式评分（条）'], ['books', '书目（本）'], ['users', '用户（人）'],
  ['ol_books', 'OL 爬虫补充（条）'], ['feat_books', '建模书目（评分≥8）'],
  ['models', '已评估模型（个）'], ['replay_events', '回放事件（条·零丢失）'], ['replay_windows', '回放统计窗口'],
];
const fmt = n => n == null ? '-' : n.toLocaleString('en-US');
</script>

<template>
  <div class="grid g4">
    <div v-for="[k, label] in cards" :key="k" class="stat">
      <b>{{ fmt(summary?.[k]) }}</b><span>{{ label }}</span>
    </div>
  </div>
  <p v-if="status" class="status" style="margin-top:12px">{{ status }}</p>

  <div class="card" style="margin-top:18px">
    <h2>评分分布（清洗后 1~10 显式评分）</h2>
    <p class="sub">0 分隐式行为共 716,109 条已在清洗阶段过滤，明细见下方清洗账目</p>
    <div ref="plot" class="plot"></div>
  </div>

  <div class="card">
    <h2>清洗账目（etl_metrics · 删除可查账）</h2>
    <p class="sub">每一步进出数量均落库，110 万 → 43.4 万显式 → 38.4 万入库</p>
    <table>
      <thead><tr><th>阶段</th><th>指标</th><th class="num">数值</th></tr></thead>
      <tbody>
        <tr v-for="r in etl" :key="r.stage + r.metric_name">
          <td>{{ r.stage }}</td><td>{{ r.metric_name }}</td>
          <td class="num">{{ fmt(r.metric_value) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
