<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue';
import * as echarts from 'echarts';

const rows = ref([]), status = ref('正在加载…'), plot = ref(null);
let chart;
const resize = () => chart?.resize();

onMounted(async () => {
  try {
    rows.value = await fetch('/api/model/metrics').then(r => r.json());
    status.value = '';
    const scored = rows.value.filter(r => r.mae != null);
    await nextTick();
    chart ??= echarts.init(plot.value);
    chart.setOption({
      animation: false, tooltip: {},
      grid: { left: 150, right: 30, top: 16, bottom: 30 },
      xAxis: { type: 'value', name: 'MAE（越低越好）', nameLocation: 'middle', nameGap: 24 },
      yAxis: { type: 'category', data: scored.map(r => r.model_name) },
      series: [{ type: 'bar', data: scored.map(r => Number(r.mae)),
                 color: '#1d4ed8', label: { show: true, position: 'right', fontSize: 11 } }],
    });
  } catch (e) { status.value = `加载失败：${e.message}`; }
});
onBeforeUnmount(() => { window.removeEventListener('resize', resize); chart?.dispose(); });
</script>

<template>
  <div class="note">统一口径：by_book 80/20 划分（seed=42）；评分预测看 MAE/RMSE，推荐排序看 Recall@10 / NDCG@10。</div>
  <div class="card">
    <h2>模型 MAE 对比（三级基准 vs MLP）</h2>
    <p class="sub">MLP 0.4845 较最强基准（作者历史均值 0.5052）降低 4.1%</p>
    <div ref="plot" class="plot-sm"></div>
  </div>
  <div class="card">
    <h2>评估指标明细（model_metrics 表）</h2>
    <table>
      <thead><tr><th>模型</th><th>数据划分</th><th class="num">MAE</th><th class="num">RMSE</th><th class="num">Recall@10</th><th class="num">NDCG@10</th><th>训练时间</th></tr></thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id">
          <td>{{ r.model_name }}</td>
          <td>{{ r.dataset_split }}</td>
          <td class="num">{{ r.mae ?? '—' }}</td>
          <td class="num">{{ r.rmse ?? '—' }}</td>
          <td class="num">{{ r.recall_at_10 ?? '—' }}</td>
          <td class="num">{{ r.ndcg_at_10 ?? '—' }}</td>
          <td>{{ r.trained_at }}</td>
        </tr>
      </tbody>
    </table>
  </div>
  <p v-if="status" class="status">{{ status }}</p>
</template>
