<!-- P4-Admin-3/4 系统运行分析（C14 推荐任务状态分布、C15 任务处理耗时；
     P1：C16 Worker 处理量趋势、C17 任务失败原因分布）
     数据源：GET /api/admin/system/task-status、/system/task-latency、
     /system/worker-throughput、/system/task-failures。
     口径：merged 为正常去重终态（灰色，非异常、不计入成功率分母）；pending/processing
     为未达终态（不计入成功率分母）；耗时 = 入队(created_at)→出队(sent_at)，含 ≤5s
     轮询等待，非纯计算耗时；failed 单独序列展示不混入成功耗时分布。 -->
<script setup>
import { computed, ref } from 'vue';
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
// ---------------- C16 Worker 处理量趋势（P1） ----------------
const gran = ref('hour');
const thrRes = useAdminResource('/system/worker-throughput', () => ({ granularity: gran.value }));
const thr = computed(() => thrRes.data.value || null);
const thrErr = computed(() => (thrRes.error.value ? describeAdminError(thrRes.error.value) : ''));
function switchGran(g) {
  if (gran.value === g) return;
  gran.value = g;
  thrRes.load();
}
const THR_STATUS_COLOR = { success: '#10b981', merged: '#94a3b8', failed: '#ef4444', pending: '#f59e0b', processing: '#0ea5e9' };
const thrOption = computed(() => {
  const d = thr.value;
  if (!d) return {};
  const keys = Object.keys(d.throughput || {}).sort();
  const byStatus = d.by_status || {};
  const set = new Set();
  keys.forEach((k) => Object.keys(byStatus[k] || {}).forEach((st) => set.add(st)));
  const order = ['success', 'merged', 'failed', 'pending', 'processing'];
  const statuses = Array.from(set).sort((a, b) => {
    const ia = order.indexOf(a); const ib = order.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
  });
  const fmtBucket = (k) => (d.granularity === 'hour' ? `${k.slice(5, 10)} ${k.slice(11, 13)}:00` : k.slice(5, 10));
  return {
    grid: { ...GRID, left: 56, right: 24, top: 48, bottom: 34 },
    legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 10, textStyle: LABEL_STYLE },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const k = keys[ps[0].dataIndex];
        return `${k}<br/>合计处理：${fmtNum(d.throughput[k])}<br/>`
          + ps.map((p) => `${p.seriesName}：${fmtNum(p.value)}`).join('<br/>');
      },
    },
    xAxis: { type: 'category', data: keys.map(fmtBucket), axisLine: AXIS_LINE, axisTick: { alignWithLabel: true }, axisLabel: { ...LABEL_STYLE, interval: 0, rotate: keys.length > 10 ? 30 : 0 } },
    yAxis: { type: 'value', name: '处理任务数（含 merged）', nameTextStyle: LABEL_STYLE, minInterval: 1, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: LABEL_STYLE },
    series: statuses.map((st) => ({
      name: st, type: 'bar', stack: 'total', barMaxWidth: 34,
      data: keys.map((k) => Number((byStatus[k] || {})[st] || 0)),
      itemStyle: { color: THR_STATUS_COLOR[st] || '#8b5cf6' },
      emphasis: { focus: 'series' },
    })),
  };
});

// ---------------- C17 任务失败原因（P1） ----------------
const failRes = useAdminResource('/system/task-failures');
const fail = computed(() => failRes.data.value || null);
const failErr = computed(() => (failRes.error.value ? describeAdminError(failRes.error.value) : ''));
const failRows = computed(() => {
  const c = (fail.value && fail.value.error_type_counts) || {};
  return Object.entries(c).map(([type, count]) => ({ type, count: Number(count) }))
    .sort((a, b) => b.count - a.count || a.type.localeCompare(b.type));
});
const failOption = computed(() => {
  const rows = failRows.value;
  return {
    grid: { ...GRID, left: 150, right: 70, top: 18, bottom: 26 },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const r = rows[ps[0].dataIndex];
        return `${r.type}<br/>失败任务数：${fmtNum(r.count)}`;
      },
    },
    xAxis: { type: 'value', minInterval: 1, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: LABEL_STYLE },
    yAxis: { type: 'category', inverse: true, data: rows.map((r) => r.type), axisLine: AXIS_LINE, axisTick: { show: false }, axisLabel: { ...LABEL_STYLE, fontSize: 12 } },
    series: [{
      type: 'bar', barMaxWidth: 28, data: rows.map((r) => r.count),
      itemStyle: { color: '#ef4444', borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', color: '#44546b', fontSize: 12 },
    }],
  };
});
const allFailuresInjected = computed(() => {
  const items = (fail.value && fail.value.items) || [];
  return items.length > 0 && items.every((i) => /^p45(1)?t/i.test(String(i.event_id || '')));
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

    <!-- C16 Worker 处理量趋势（P1） -->
    <ChartCard
      title="C16 · Worker 处理量趋势（按小时 / 按日，按状态堆叠）"
      note="口径：t_event_outbox WHERE sent_at IS NOT NULL，按 sent_at 分桶计数（hour/day），并按 status 堆叠。merged 计入 Worker 处理量（Worker 确实处理了它们），其时间戳为被合并时刻——吞吐含义是「Worker 每轮处理事件数」而非「生成批次数」；无心跳字段，不提供 Worker 存活判断。"
      :time="thr ? `统计时间范围：${thr.time_range?.note || '—'}　·　数据生成时间：${fmtTime(thr.generated_at)}　·　最近处理时间：${fmtTime(thr.last_sent_at)}　·　合计处理事件 ${fmtNum(thr.total_processed)}` : ''"
      :loading="thrRes.loading.value" :error="thrErr" :empty="!!(thr && thr.empty)"
      empty-text="暂无已处理任务（空结果）"
      @retry="thrRes.load()"
    >
      <template v-if="thr">
        <div class="filter-row">
          <span>统计粒度：</span>
          <button class="act small" :class="{ active: gran === 'hour' }" @click="switchGran('hour')">按小时</button>
          <button class="act small" :class="{ active: gran === 'day' }" @click="switchGran('day')">按日</button>
          <span class="status">当前返回粒度：{{ thr.granularity }}；柱高 = 该时段处理事件总数（按状态堆叠）</span>
        </div>
        <EChart :option="thrOption" height="280px" />
        <p class="foot-note">{{ thr.note }}</p>
      </template>
    </ChartCard>

    <!-- C17 任务失败原因分布（P1） -->
    <ChartCard
      title="C17 · 任务失败原因分布（错误类型分类 + 脱敏明细）"
      note="口径：t_event_outbox status='failed' 全量（明细 limit 100）；错误类型按 payload_json.error 冒号前缀归类；仅返回脱敏白名单字段（不返回 payload_json 原文），error 服务端截断 ≤200 字符。失败数为 0 时显示「无失败任务」占位，不虚构数据。"
      :time="fail ? `统计时间范围：${fail.time_range?.note || '—'}　·　数据生成时间：${fmtTime(fail.generated_at)}　·　失败任务数 ${fmtNum(fail.failed_total)}` : ''"
      :loading="failRes.loading.value" :error="failErr" :empty="!!(fail && (fail.empty || fail.failed_total === 0))"
      empty-text="无失败任务（空结果）"
      @retry="failRes.load()"
    >
      <template v-if="fail">
        <div class="sub-title">按错误类型计数</div>
        <EChart :option="failOption" height="210px" />
        <div class="sub-title">失败任务明细（脱敏字段）</div>
        <div class="table-wrap">
          <table class="mini-table">
            <thead>
              <tr><th>outbox_id</th><th>event_id</th><th>错误类型</th><th class="num">重试次数</th><th>failed_at</th><th>error（≤200 字符）</th></tr>
            </thead>
            <tbody>
              <tr v-for="i in fail.items" :key="i.outbox_id">
                <td>{{ i.outbox_id }}</td>
                <td class="mono">{{ i.event_id }}</td>
                <td>{{ i.error_type }}</td>
                <td class="num">{{ i.retry_count }}</td>
                <td>{{ fmtTime(i.failed_at) }}</td>
                <td class="mono err-msg">{{ i.error }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="foot-note" v-if="allFailuresInjected">说明：当前失败样本均为 P4-5.1 验收测试注入（event_id 以 p45t / p451t 开头），含验收测试流量，不代表线上真实故障率；后续真实失败以本表明细为准。</p>
        <p class="foot-note">{{ fail.payload_note }}</p>
      </template>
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
.filter-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 8px; font-size: 13px; color: #44546b; }
button.act.small { padding: 4px 12px; font-size: 12px; background: #fff; color: #16337f; border: 1px solid var(--line); }
button.act.small.active { background: #1d4ed8; color: #fff; border-color: #1d4ed8; }
.table-wrap { overflow-x: auto; }
.mono { font-family: ui-monospace, Consolas, monospace; font-size: 12px; }
.err-msg { max-width: 420px; word-break: break-all; white-space: normal; }
</style>
