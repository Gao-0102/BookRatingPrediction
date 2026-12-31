<!-- P4-Admin-3 系统运行分析（C14 推荐任务状态分布、C15 任务处理耗时）
     数据源：GET /api/admin/system/task-status、/system/task-latency。
     口径：merged 为正常去重终态（灰色，非异常、不计入成功率分母）；pending/processing
     为未达终态（不计入成功率分母）；耗时 = 入队(created_at)→出队(sent_at)，含 ≤5s
     轮询等待，非纯计算耗时；failed 单独序列展示不混入成功耗时分布。 -->
<script setup>
import { computed } from 'vue';
import { useAdminResource } from './useAdminResource.js';
import { describeAdminError } from './api.js';
import { fmtNum, fmtTime } from './format.js';
import { GRID, AXIS_LINE, SPLIT_LINE, LABEL_STYLE } from './chartBase.js';
import ChartCard from './components/ChartCard.vue';
import EChart from './components/EChart.vue';

const statusRes = useAdminResource('/system/task-status');
const latRes = useAdminResource('/system/task-latency');
const statusErr = computed(() => (statusRes.error.value ? describeAdminError(statusRes.error.value) : ''));
const latErr = computed(() => (latRes.error.value ? describeAdminError(latRes.error.value) : ''));

// ---------------- C14 ----------------
const statusDefs = computed(() => {
  const d = statusRes.data.value || {};
  const rows = [
    { key: 'success', label: 'success（执行成功）', v: d.success ?? 0, color: '#10b981' },
    { key: 'failed', label: 'failed（执行失败）', v: d.failed ?? 0, color: '#ef4444' },
    { key: 'merged', label: 'merged（正常去重终态）', v: d.merged ?? 0, color: '#94a3b8' },
    { key: 'pending', label: 'pending（待处理）', v: d.pending ?? 0, color: '#f59e0b' },
    { key: 'processing', label: 'processing（处理中）', v: d.processing ?? 0, color: '#0ea5e9' },
  ];
  if (d.other) {
    Object.entries(d.other).forEach(([k, v]) => rows.push({ key: k, label: `${k}（未知新状态）`, v, color: '#8b5cf6' }));
  }
  return rows;
});
const statusOption = computed(() => {
  const rows = statusDefs.value;
  return {
    tooltip: { trigger: 'item', formatter: (p) => `${p.name}<br/>任务数：${fmtNum(p.value)}（${p.percent}%）` },
    legend: { bottom: 0, itemWidth: 12, itemHeight: 10, textStyle: LABEL_STYLE },
    series: [{
      type: 'pie', radius: ['50%', '74%'], center: ['50%', '42%'],
      label: { show: false }, labelLine: { show: false },
      data: rows.map((r) => ({ name: r.label, value: r.v, itemStyle: { color: r.color } })),
    }],
  };
});

// ---------------- C15 ----------------
const latChart = computed(() => {
  const d = latRes.data.value;
  const ok = (d && d.success_merged) || {};
  const f = (d && d.failed) || {};
  const cats = ['P50（秒）', 'P95（秒）', '最大值（秒）'];
  return {
    grid: { ...GRID, left: 56, right: 24, top: 52, bottom: 32 },
    legend: { top: 0, right: 0, itemWidth: 12, itemHeight: 10, textStyle: LABEL_STYLE },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => ps.map((p) => `${p.seriesName} · ${p.axisValue}：${p.value === null || p.value === undefined ? '—' : Number(p.value).toFixed(2)} 秒`).join('<br/>'),
    },
    xAxis: { type: 'category', data: cats, axisLine: AXIS_LINE, axisLabel: LABEL_STYLE },
    yAxis: { type: 'value', name: '耗时（秒）', nameTextStyle: LABEL_STYLE, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: LABEL_STYLE },
    series: [
      { name: `success + merged（n=${fmtNum(ok.count)}）`, type: 'bar', barMaxWidth: 44, data: [ok.p50_s ?? null, ok.p95_s ?? null, ok.max_s ?? null], itemStyle: { color: '#1d4ed8', borderRadius: [4, 4, 0, 0] } },
      { name: `failed（n=${fmtNum(f.count)}）`, type: 'bar', barMaxWidth: 44, data: [f.p50_s ?? null, f.p95_s ?? null, f.max_s ?? null], itemStyle: { color: '#ef4444', borderRadius: [4, 4, 0, 0] } },
    ],
  };
});
const over60 = computed(() => {
  const d = latRes.data.value;
  if (!d) return [];
  const a = ((d.success_merged && d.success_merged.over_60s) || []).map((x) => ({ ...x, group: 'success/merged' }));
  const b = ((d.failed && d.failed.over_60s) || []).map((x) => ({ ...x, group: 'failed' }));
  return a.concat(b);
});
</script>

<template>
  <div class="admin-page" data-page="system">
    <!-- C14 -->
    <ChartCard
      title="C14 · 推荐任务状态分布（t_event_outbox 全量）"
      note="口径：t_event_outbox GROUP BY status（5 个已知状态 + 未知新值归入 other 如实展示）。merged = 任务需求被后续任务合并执行（正常去重终态，灰色扇区、非异常、非失败），单独展示不计入成功率；pending/processing 未达终态不计入成功率（定义见管理总览「已执行终态任务成功率」）。"
      :time="statusRes.data.value ? `统计时间范围：${statusRes.data.value.time_range?.note || '—'}　·　数据生成时间：${fmtTime(statusRes.data.value.generated_at)}　·　任务总数 ${fmtNum(statusRes.data.value.total)}` : ''"
      :loading="statusRes.loading.value" :error="statusErr" :empty="!!(statusRes.data.value && statusRes.data.value.total === 0)"
      empty-text="暂无任务（空结果）"
      @retry="statusRes.load()"
    >
      <div v-if="statusRes.data.value" class="grid g2">
        <EChart :option="statusOption" height="300px" />
        <div class="st-list">
          <div class="st-row" v-for="r in statusDefs" :key="r.key">
            <span class="dot" :style="{ background: r.color }"></span>
            <span class="st-label">{{ r.label }}</span>
            <b class="num">{{ fmtNum(r.v) }}</b>
          </div>
          <p class="st-note">{{ statusRes.data.value.merged_note }}</p>
        </div>
      </div>
    </ChartCard>

    <!-- C15 -->
    <ChartCard
      title="C15 · 任务处理耗时（分位摘要：P50 / P95 / 最大值）"
      note="口径：耗时 = 任务入队(created_at) → Worker 完成出队(sent_at)，含 ≤5s 轮询等待，非纯计算耗时；failed 以 payload 内 failed_at 为终态时刻（sent_at 实测可为 NULL），单独序列展示、不混入成功耗时分布。说明：接口返回分位摘要，无逐任务散点明细，故以分位对比条呈现（适配真实 API 响应）。"
      :time="latRes.data.value ? `数据生成时间：${fmtTime(latRes.data.value.generated_at)}` : ''"
      :loading="latRes.loading.value" :error="latErr" :empty="!!(latRes.data.value && latRes.data.value.empty)"
      empty-text="暂无任务耗时数据（空结果）"
      @retry="latRes.load()"
    >
      <div v-if="latRes.data.value">
        <EChart :option="latChart" height="280px" />
        <div class="over60">
          <div class="sub-title">超过 60 秒的异常耗时任务</div>
          <div v-if="!over60.length" class="status">无超过 60 秒的任务。</div>
          <table v-else class="mini-table">
            <thead><tr><th>分组</th><th>outbox_id</th><th class="num">耗时（秒）</th></tr></thead>
            <tbody>
              <tr v-for="r in over60" :key="r.group + r.outbox_id">
                <td>{{ r.group }}</td><td>{{ r.outbox_id }}</td><td class="num">{{ Number(r.latency_s).toFixed(3) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="foot-note">{{ latRes.data.value.note }}</p>
      </div>
    </ChartCard>
  </div>
</template>

<style scoped>
.st-list { display: flex; flex-direction: column; gap: 8px; justify-content: center; }
.st-row { display: flex; align-items: center; gap: 8px; font-size: 13px; color: #44546b; background: #f8fafd; border: 1px solid #e3eaf4; border-radius: 8px; padding: 7px 10px; }
.st-row .dot { width: 10px; height: 10px; border-radius: 50%; flex: 0 0 auto; }
.st-row .st-label { flex: 1; }
.st-row .num { font-variant-numeric: tabular-nums; color: #16337f; }
.st-note { color: #67748e; font-size: 12px; margin: 4px 0 0; line-height: 1.6; }
.over60 { margin-top: 8px; }
.sub-title { color: #44546b; font-size: 13px; font-weight: 600; margin-bottom: 4px; }
.mini-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.mini-table th, .mini-table td { padding: 6px 8px; border-bottom: 1px solid var(--line); }
.foot-note { margin: 10px 0 0; color: #67748e; font-size: 12px; line-height: 1.6; }
</style>
