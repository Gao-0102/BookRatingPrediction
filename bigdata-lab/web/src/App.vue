<script setup>
import { ref, onMounted, onBeforeUnmount, nextTick } from 'vue';
import * as echarts from 'echarts';
const rows = ref([]), status = ref(''), busy = ref(false), plot = ref(null);
let chart;
const resize = () => chart?.resize();
async function refresh() {
  busy.value = true;
  status.value = '正在读取统计结果…';
  try {
    const response = await fetch('/api/stats');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    rows.value = await response.json();
    await nextTick();
    chart ??= echarts.init(plot.value);
    chart.setOption({ animation: false, aria: { enabled: true }, tooltip: {},
      grid: { left: 55, right: 20, top: 20, bottom: 35 },
      xAxis: { type: 'category', data: rows.value.map(r => r.city) },
      yAxis: { type: 'value', name: '金额' },
      series: [{ name: '订单总金额', type: 'bar', color: '#1d4ed8', data: rows.value.map(r => r.total), label: { show: true, position: 'top' } }]
    });
    status.value = rows.value.length ? `已读取 ${rows.value.length} 个城市` : '暂无结果，请先运行批处理 smoke test。';
  } catch (error) { status.value = `读取失败：${error.message}。请检查 API 和 MySQL 后重试。`; }
  finally { busy.value = false; }
}
onMounted(() => { refresh(); window.addEventListener('resize', resize); });
onBeforeUnmount(() => { window.removeEventListener('resize', resize); chart?.dispose(); });
</script>

<template>
  <main>
    <p class="eyebrow">大数据实训 / 合成样本</p>
    <h1>城市订单统计</h1>
    <p>Python → HDFS → Spark SQL → MySQL</p>
    <button @click="refresh" :disabled="busy">{{ busy ? '读取中…' : '刷新结果' }}</button>
    <p role="status" aria-live="polite">{{ status }}</p>
    <div ref="plot" class="plot" role="img" aria-label="各城市订单总金额柱状图，精确数据见下表"></div>
    <table><caption>城市订单明细</caption><thead><tr><th scope="col">城市</th><th scope="col">有效订单数</th><th scope="col">总金额</th></tr></thead>
      <tbody><tr v-for="r in rows" :key="r.city"><th scope="row">{{ r.city }}</th><td>{{ r.n }}</td><td>{{ r.total }}</td></tr></tbody>
    </table>
  </main>
</template>

<style>
:root { font-family: system-ui, 'Microsoft YaHei', sans-serif; color: #172033; background: #f3f6fa; font-size: 16px; line-height: 1.6; }
* { box-sizing: border-box; }
main { max-width: 900px; margin: 32px auto; padding: clamp(16px, 4vw, 40px); background: white; border: 1px solid #d6deea; border-radius: 12px; }
h1 { margin: 0; font-size: clamp(26px, 5vw, 38px); }
.eyebrow { color: #475569; }
button { min-height: 44px; padding: 8px 20px; background: #1d4ed8; border: 0; border-radius: 6px; color: white; font: inherit; cursor: pointer; }
button:disabled { opacity: .65; cursor: wait; }
button:focus-visible { outline: 3px solid #0f172a; outline-offset: 4px; }
.plot { width: 100%; height: 320px; }
table { width: 100%; border-collapse: collapse; text-align: left; }
caption { text-align: left; font-weight: 600; padding: 12px 0; }
th, td { padding: 12px 8px; border-bottom: 1px solid #d6deea; }
</style>
