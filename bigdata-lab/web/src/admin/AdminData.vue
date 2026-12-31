<!-- P4-Admin-3 数据分析（C2 数据管线规模漏斗 + OL 规模卡；C3 BX 显式评分分布）
     数据源：GET /api/admin/data/pipeline、GET /api/admin/data/rating-distribution。
     口径：C2 BX 5 阶段取 etl_metrics 的 bx_raw2clean 记账（课程阶段四 Spark 批处理
     clean_bookcrossing.py，run clean-bx-20261207-083657，2026-12-07 静态快照，
     入仓表 bx_ratings_clean）；与建模阶段四 NCF 审计（2026-12-25，build_datasets.py
     explicit_ratings.csv → 统一书目 270,997）口径不同，不做对照（见 C2 说明）。
     OL 2,443 为独立采集记录数，不与 BX 同序列混画。
     C3 为 Book-Crossing 历史数据集评分（非平台实时评分），0 分已在清洗阶段删除。 -->
<script setup>
import { computed } from 'vue';
import { useAdminResource } from './useAdminResource.js';
import { describeAdminError } from './api.js';
import { fmtNum, fmtTime } from './format.js';
import { GRID, AXIS_LINE, SPLIT_LINE, LABEL_STYLE } from './chartBase.js';
import ChartCard from './components/ChartCard.vue';
import EChart from './components/EChart.vue';

const pipe = useAdminResource('/data/pipeline');
const dist = useAdminResource('/data/rating-distribution');

const pipeErr = computed(() => (pipe.error.value ? describeAdminError(pipe.error.value) : ''));
const distErr = computed(() => (dist.error.value ? describeAdminError(dist.error.value) : ''));

// etl_metrics 行 → {stage: {metric_name: value}}
const etlMap = computed(() => {
  const rows = (pipe.data.value && pipe.data.value.pipeline) || [];
  const out = {};
  rows.forEach((r) => {
    const st = r.stage || 'unknown';
    out[st] = out[st] || {};
    out[st][r.metric_name] = Number(r.metric_value);
  });
  return out;
});
const bxEtl = computed(() => etlMap.value.bx_raw2clean || {});
const olEtl = computed(() => etlMap.value.ol_raw2clean || {});

const funnelStages = computed(() => [
  { key: 'ratings_in_raw', label: '原始评分', val: bxEtl.value.ratings_in_raw, color: '#1d4ed8' },
  { key: 'ratings_implicit_0_dropped', label: '0 分隐式评分（删除）', val: bxEtl.value.ratings_implicit_0_dropped, color: '#94a3b8' },
  { key: 'ratings_explicit_1_10', label: '显式评分 1–10（保留）', val: bxEtl.value.ratings_explicit_1_10, color: '#0ea5e9' },
  { key: 'ratings_unmatched_isbn', label: 'ISBN 未匹配（剔除）', val: bxEtl.value.ratings_unmatched_isbn, color: '#f59e0b' },
  { key: 'ratings_joined_clean', label: '清洗后入仓', val: bxEtl.value.ratings_joined_clean, color: '#10b981' },
]);

const funnelOption = computed(() => {
  const stages = funnelStages.value.filter((s) => Number.isFinite(s.val));
  return {
    grid: { ...GRID, left: 140, right: 90, top: 20, bottom: 24 },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const p = ps[0];
        const raw = stages[p.dataIndex];
        return `${raw.label}<br/>条数：${fmtNum(raw.val)}`;
      },
    },
    xAxis: { type: 'value', axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: { ...LABEL_STYLE, formatter: (v) => fmtNum(v) } },
    yAxis: {
      type: 'category', inverse: true,
      data: stages.map((s) => s.label),
      axisLine: AXIS_LINE, axisTick: { show: false }, axisLabel: { ...LABEL_STYLE, fontSize: 12 },
    },
    series: [{
      type: 'bar', barMaxWidth: 26,
      data: stages.map((s) => ({ value: s.val, itemStyle: { color: s.color, borderRadius: [0, 4, 4, 0] } })),
      label: { show: true, position: 'right', color: '#44546b', fontSize: 12, formatter: (p) => fmtNum(p.value) },
    }],
  };
});

// C3
const distOption = computed(() => {
  const d = (dist.data.value && dist.data.value.distribution) || {};
  const keys = Object.keys(d).sort((a, b) => Number(a) - Number(b));
  const total = Number(dist.data.value?.total || 0);
  return {
    grid: { ...GRID, left: 64, right: 20, top: 36, bottom: 46 },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const p = ps[0];
        const share = total ? ((p.value / total) * 100).toFixed(2) + '%' : '—';
        return `评分 ${p.name} 分<br/>条数：${fmtNum(p.value)}（占比 ${share}）`;
      },
    },
    xAxis: { type: 'category', name: '评分（分）', nameLocation: 'middle', nameGap: 26, nameTextStyle: LABEL_STYLE, data: keys, axisLine: AXIS_LINE, axisLabel: LABEL_STYLE },
    yAxis: { type: 'value', name: '评分条数', nameTextStyle: LABEL_STYLE, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: { ...LABEL_STYLE, formatter: (v) => (v >= 10000 ? `${v / 10000}万` : String(v)) } },
    series: [{
      type: 'bar', barMaxWidth: 40,
      data: keys.map((k) => d[k]),
      itemStyle: { color: '#1d4ed8', borderRadius: [4, 4, 0, 0] },
      label: { show: true, position: 'top', color: '#5b6b85', fontSize: 11, formatter: (p) => (p.value >= 10000 ? `${(p.value / 10000).toFixed(1)}万` : p.value) },
    }],
  };
});
</script>

<template>
  <div class="admin-page" data-page="data">
    <!-- C2 数据管线规模 -->
    <ChartCard
      title="C2 · 数据管线规模漏斗（BX 评分清洗 5 阶段）"
      note="来源与口径：etl_metrics 表的 bx_raw2clean 记账（课程阶段四 Spark 清洗 clean_bookcrossing.py，run clean-bx-20261207-083657，2026-12-07 静态快照；入仓表 bx_ratings_clean）。归档 Ratings.csv 共 1,149,780 行 → 0 分评分 716,109 条删除 → 显式 1–10 分 433,671 → 按 ISBN 内连接 bx_books_clean（270,930 本）并 (user,isbn) 去重后入仓 383,793；第 4 项 49,878 为未入仓差额（含 ISBN 未匹配、空 ISBN 及重复对去重），非仅「ISBN 未匹配」。各项为独立记账，非严格单调递减漏斗。注意：建模阶段四 NCF 交互审计（interaction_data_audit.json，2026-12-25，explicit_ratings.csv → 统一书目 270,997，先按 ISBN 去重且将空 ISBN 记为非法）为另一口径：显式 433,632 / 已关联 384,074 / 未关联 49,558，与本图不可直接对照或相减。"
      :time="pipe.data.value ? `数据生成时间：${fmtTime(pipe.data.value.generated_at)}（etl_metrics 为清洗批次静态快照）` : ''"
      :loading="pipe.loading.value" :error="pipeErr" :empty="!!(pipe.data.value && !pipe.data.value.pipeline?.length)"
      empty-text="etl_metrics 无数据（空结果）"
      @retry="pipe.load()"
    >
      <EChart :option="funnelOption" height="260px" />

      <template #footer>
        <div class="ol-card" v-if="pipe.data.value">
          <div class="ol-title">Open Library 采集规模（独立数据源，不与 BX 混为同一序列）</div>
          <div class="ol-vals">
            <span>采集记录数 <b>{{ fmtNum(olEtl.rows_in_raw) }}</b></span>
            <span>清洗后 <b>{{ fmtNum(olEtl.rows_out_clean) }}</b></span>
            <span>丢弃：无标题 <b>{{ fmtNum(olEtl.rows_dropped_no_title ?? 0) }}</b></span>
            <span>丢弃：无有效 ISBN <b>{{ fmtNum(olEtl.rows_dropped_no_valid_isbn ?? 0) }}</b></span>
          </div>
          <div class="ol-note">OL 记录为「采集条数」而非「评分条数」，仅作增强属性来源展示。</div>
        </div>
      </template>
    </ChartCard>

    <!-- C3 评分分布 -->
    <ChartCard
      title="C3 · BX 显式评分分布（1–10 分）"
      note="口径：bx_ratings_clean 全量显式评分（1–10 分）；Book-Crossing 历史数据集评分，非平台用户实时评分；0 分隐式评分已在清洗阶段删除（见 C2 漏斗「0 分隐式评分（删除）」），不在本表内。"
      :time="dist.data.value ? `数据生成时间：${fmtTime(dist.data.value.generated_at)}　·　合计 ${fmtNum(dist.data.value.total)} 条` : ''"
      :loading="dist.loading.value" :error="distErr" :empty="!!(dist.data.value && dist.data.value.empty)"
      empty-text="无评分数据（空结果）"
      @retry="dist.load()"
    >
      <EChart :option="distOption" height="320px" />
    </ChartCard>
  </div>
</template>

<style scoped>
.ol-card { line-height: 1.8; }
.ol-title { color: #44546b; font-size: 12px; font-weight: 600; }
.ol-vals { display: flex; flex-wrap: wrap; gap: 6px 18px; color: #67748e; font-size: 12px; }
.ol-vals b { color: #16337f; font-variant-numeric: tabular-nums; }
.ol-note { color: #8a97ab; font-size: 12px; }
</style>
