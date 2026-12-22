<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue';
import * as echarts from 'echarts';

const windows = ref([]), status = ref('正在加载…'), plot = ref(null);
let chart;
const resize = () => chart?.resize();

onMounted(async () => {
  try {
    const data = await fetch('/api/stream/replay').then(r => r.json());
    windows.value = data.windows;
    status.value = data.windows.length ? '' : '暂无窗口数据';
    await nextTick();
    chart ??= echarts.init(plot.value);
    chart.setOption({
      animation: false, tooltip: { trigger: 'axis' },
      legend: { data: ['窗口评分条数', '窗口均分'] },
      grid: { left: 60, right: 60, top: 40, bottom: 70 },
      xAxis: { type: 'category', data: data.windows.map(w => w.window_start),
               axisLabel: { rotate: 40, fontSize: 10 } },
      yAxis: [{ type: 'value', name: '条数' }, { type: 'value', name: '均分', min: 0, max: 10, splitLine: { show: false } }],
      series: [
        { name: '窗口评分条数', type: 'bar', data: data.windows.map(w => w.n_ratings), color: '#1d4ed8' },
        { name: '窗口均分', type: 'line', yAxisIndex: 1, data: data.windows.map(w => w.avg_rating), color: '#c2410c', smooth: true },
      ],
    });
  } catch (e) { status.value = `加载失败：${e.message}`; }
});
onBeforeUnmount(() => { window.removeEventListener('resize', resize); chart?.dispose(); });
</script>

<template>
  <div class="note">本页数据为<b>历史事件回放 · 模拟时间</b>：383,793 条真实评分按"每 1000 条推进 1 个模拟秒"写入 Kafka（3 分区），Spark Streaming 按 10s 窗口统计——非真实发生时间。</div>
  <div class="card">
    <h2>Kafka → Spark Streaming 窗口序列（{{ windows.length }} 个窗口）</h2>
    <p class="sub">窗口内评分条数（柱）与均分（线）；回放完成后按分区 offset 核对，与源数据零丢失</p>
    <div ref="plot" class="plot"></div>
  </div>
  <div class="card">
    <table>
      <thead><tr><th>运行批次 run_id</th><th>窗口起点（模拟时间）</th><th class="num">评分条数</th><th class="num">均分</th></tr></thead>
      <tbody>
        <tr v-for="w in windows.slice(0, 20)" :key="w.window_start">
          <td>{{ w.run_id }}</td><td>{{ w.window_start }}</td>
          <td class="num">{{ w.n_ratings.toLocaleString('en-US') }}</td>
          <td class="num">{{ w.avg_rating ? Number(w.avg_rating).toFixed(2) : '—' }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="windows.length > 20" class="status" style="margin-top:8px">仅显示前 20 个窗口，图表包含全部 {{ windows.length }} 个</p>
  </div>
  <p v-if="status" class="status">{{ status }}</p>
</template>
