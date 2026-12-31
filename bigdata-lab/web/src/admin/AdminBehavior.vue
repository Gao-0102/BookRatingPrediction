<!-- P4-Admin-3 用户行为分析（C6 行为类型分布、C7 每日行为趋势、C8 全局兴趣状态聚合）
     数据源：GET /api/admin/behavior/type-distribution、/behavior/daily-trend、/interest-overview。
     口径纪律：事件记录次数 ≠ 有效状态 ≠ 状态跳变次数 ≠ 任务数（五对象严格区分）；
     趋势按 event_time（事件发生时间）统计，晚到事件会回填历史日期；
     C8 为全局聚合（v2.1 撤销单用户视角），不含任何单用户画像/行为明细。 -->
<script setup>
import { computed, ref } from 'vue';
import { useAdminResource } from './useAdminResource.js';
import { describeAdminError } from './api.js';
import { fmtNum, fmtPct, fmtTime } from './format.js';
import { GRID, AXIS_LINE, SPLIT_LINE, LABEL_STYLE, PALETTE } from './chartBase.js';
import ChartCard from './components/ChartCard.vue';
import EChart from './components/EChart.vue';

// ---------------- C6 ----------------
const typeRes = useAdminResource('/behavior/type-distribution');
const typeErr = computed(() => (typeRes.error.value ? describeAdminError(typeRes.error.value) : ''));
const TYPE_ORDER = ['view', 'rating', 'favorite', 'unfavorite', 'search'];
const TYPE_CN = { view: '浏览 view', rating: '评分 rating', favorite: '收藏 favorite', unfavorite: '取消收藏 unfavorite', search: '搜索 search', click_recommendation: '推荐点击 click_recommendation' };
const eventTypes = computed(() => {
  const ev = (typeRes.data.value && typeRes.data.value.event_counts) || {};
  const keys = Object.keys(ev);
  const ordered = TYPE_ORDER.filter((k) => keys.includes(k));
  keys.filter((k) => !TYPE_ORDER.includes(k)).sort().forEach((k) => ordered.push(k));
  return ordered;
});
const typeOption = computed(() => {
  const ev = (typeRes.data.value && typeRes.data.value.event_counts) || {};
  const cats = eventTypes.value;
  const platform = cats.map((k) => (ev[k]?.by_user_type?.platform_user_id ?? 0));
  const bx = cats.map((k) => (ev[k]?.by_user_type?.bx_user_id ?? 0));
  return {
    grid: { ...GRID, left: 56, right: 20, top: 56, bottom: 40 },
    legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 10, textStyle: LABEL_STYLE },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: { type: 'category', data: cats.map((k) => TYPE_CN[k] || k), axisLine: AXIS_LINE, axisLabel: { ...LABEL_STYLE, interval: 0 } },
    yAxis: { type: 'value', name: '事件次数', nameTextStyle: LABEL_STYLE, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: LABEL_STYLE },
    series: [
      { name: '平台用户（platform_user_id）', type: 'bar', stack: 'total', barMaxWidth: 42, data: platform, itemStyle: { color: PALETTE[0] } },
      { name: 'BX 内部链路（bx_user_id）', type: 'bar', stack: 'total', barMaxWidth: 42, data: bx, itemStyle: { color: '#94a3b8' } },
    ],
  };
});
const effStates = computed(() => {
  const d = typeRes.data.value;
  if (!d) return [];
  const e = d.effective_states || {};
  return [
    { label: '当前有效收藏', v: e.favorite_active, note: 't_user_book_state WHERE favorite_active=1（状态值，非事件数）' },
    { label: '当前有效评分', v: e.current_rating_set, note: 't_user_book_state WHERE current_rating IS NOT NULL' },
    { label: '兴趣状态跳变次数', v: e.interest_state_changes, note: 'SUM(state_seq)；同分重评/重复收藏不跳变' },
    { label: '行为产生的推荐任务数', v: d.recommendation_tasks_total, note: 't_event_outbox 计数（多事件可合并为一任务）' },
  ];
});

// ---------------- C7 ----------------
function isoDate(d) {
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
const today = new Date();
const defFrom = new Date(today.getTime() - 29 * 86400000);
const fromVal = ref(isoDate(defFrom));
const toVal = ref(isoDate(today));
const trendRes = useAdminResource('/behavior/daily-trend', () => ({ from: fromVal.value, to: toVal.value }));
const trendErr = computed(() => (trendRes.error.value ? describeAdminError(trendRes.error.value) : ''));
const trendOption = computed(() => {
  const tr = (trendRes.data.value && trendRes.data.value.trend) || {};
  const days = Object.keys(tr).sort();
  const typeSet = new Set();
  days.forEach((d) => Object.keys(tr[d]).forEach((t) => typeSet.add(t)));
  const types = Array.from(typeSet);
  // 排序保证稳定图例
  const ordered = TYPE_ORDER.filter((t) => types.includes(t)).concat(types.filter((t) => !TYPE_ORDER.includes(t)).sort());
  const series = ordered.map((t, i) => ({
    name: TYPE_CN[t] || t, type: 'line', smooth: false, symbol: 'circle', symbolSize: 5,
    lineStyle: { width: 2 }, itemStyle: { color: PALETTE[i % PALETTE.length] },
    data: days.map((d) => tr[d][t] ?? 0),
  }));
  const totals = (trendRes.data.value && trendRes.data.value.daily_totals) || {};
  if (days.length) {
    series.push({
      name: '当日合计', type: 'line', smooth: false, symbol: 'none',
      lineStyle: { width: 1.5, type: 'dashed', color: '#667085' }, itemStyle: { color: '#667085' },
      data: days.map((d) => totals[d] ?? 0),
    });
  }
  return {
    grid: { ...GRID, left: 56, right: 20, top: 60, bottom: 40 },
    legend: { top: 0, left: 0, itemWidth: 14, itemHeight: 8, textStyle: LABEL_STYLE, type: 'scroll' },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', boundaryGap: false, data: days, axisLine: AXIS_LINE, axisLabel: { ...LABEL_STYLE, formatter: (v) => String(v).slice(5) } },
    yAxis: { type: 'value', name: '事件次数', nameTextStyle: LABEL_STYLE, minInterval: 1, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: LABEL_STYLE },
    series,
  };
});
const trendDayCount = computed(() => Object.keys((trendRes.data.value && trendRes.data.value.trend) || {}).length);

// ---------------- C8 ----------------
const interestRes = useAdminResource('/interest-overview');
const interestErr = computed(() => (interestRes.error.value ? describeAdminError(interestRes.error.value) : ''));
const histOption = computed(() => {
  const h = (interestRes.data.value && interestRes.data.value.state_version && interestRes.data.value.state_version.histogram) || {};
  const keys = Object.keys(h);
  return {
    grid: { ...GRID, left: 56, right: 20, top: 36, bottom: 40 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: { type: 'category', name: 'state_version 区间', nameTextStyle: LABEL_STYLE, data: keys, axisLine: AXIS_LINE, axisLabel: LABEL_STYLE },
    yAxis: { type: 'value', name: '用户数', nameTextStyle: LABEL_STYLE, minInterval: 1, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: LABEL_STYLE },
    series: [{
      type: 'bar', barMaxWidth: 40, data: keys.map((k) => h[k]),
      itemStyle: { color: PALETTE[1], borderRadius: [4, 4, 0, 0] },
      label: { show: true, position: 'top', color: '#5b6b85', fontSize: 11 },
    }],
  };
});
const sourceOption = computed(() => {
  const src = (interestRes.data.value && interestRes.data.value.interest_source_distribution) || {};
  const keys = Object.keys(src);
  return {
    grid: { ...GRID, left: 110, right: 40, top: 20, bottom: 28 },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: { type: 'value', minInterval: 1, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: LABEL_STYLE },
    yAxis: { type: 'category', data: keys, axisLine: AXIS_LINE, axisTick: { show: false }, axisLabel: LABEL_STYLE },
    series: [{
      type: 'bar', barMaxWidth: 28, data: keys.map((k) => src[k]),
      itemStyle: { color: PALETTE[2], borderRadius: [0, 4, 4, 0] },
      label: { show: true, position: 'right', color: '#44546b', fontSize: 12 },
    }],
  };
});
const profileStatus = computed(() => (interestRes.data.value && interestRes.data.value.profile_status_distribution) || null);
</script>

<template>
  <div class="admin-page" data-page="behavior">
    <!-- C6 -->
    <ChartCard
      title="C6 · 用户行为类型分布（事件次数 · 按用户空间拆分）"
      note="口径：t_behavior_event 行计数（append-only 事件记录次数，含被去重的重复提交）；图例区分平台用户与 BX 内部令牌链路（验收测试流量，GAP-5）。事件次数 ≠ 当前有效收藏/评分状态。"
      :time="typeRes.data.value ? `统计时间范围：${typeRes.data.value.time_range?.note || '—'}　·　数据生成时间：${fmtTime(typeRes.data.value.generated_at)}　·　事件合计 ${fmtNum(typeRes.data.value.event_total)}` : ''"
      :loading="typeRes.loading.value" :error="typeErr" :empty="!!(typeRes.data.value && typeRes.data.value.empty)"
      empty-text="暂无行为事件（空结果）"
      @retry="typeRes.load()"
    >
      <EChart :option="typeOption" height="300px" />
      <div class="sub-note" v-if="typeRes.data.value">
        注：click_recommendation（推荐点击）当前为 0 条，未出现在数据中（推荐页点击事件尚无流量，GAP-1），不虚构该类目。
      </div>
      <template #footer>
        <div class="eff-wrap" v-if="typeRes.data.value">
          <div class="eff-title">有效状态与任务（与事件次数并列，口径互不混算）</div>
          <div class="eff-grid">
            <div class="eff-item" v-for="s in effStates" :key="s.label">
              <span class="eff-label">{{ s.label }}</span>
              <b>{{ fmtNum(s.v) }}</b>
              <span class="eff-note">{{ s.note }}</span>
            </div>
          </div>
          <div class="sub-note">{{ typeRes.data.value.caliber_note }}</div>
        </div>
      </template>
    </ChartCard>

    <!-- C7 -->
    <ChartCard
      title="C7 · 每日用户行为趋势（按日 × 事件类型）"
      note="口径：GROUP BY DATE(event_time)（客户端事件发生时间，业务语义）；晚到事件会回填历史日期，趋势不是不可变的。含 event_type 维度与当日合计（虚线）。"
      :time="trendRes.data.value ? `时间范围：${fromVal} 至 ${toVal}　·　数据生成时间：${fmtTime(trendRes.data.value.generated_at)}` : ''"
      :loading="trendRes.loading.value" :error="trendErr" :empty="!!(trendRes.data.value && trendRes.data.value.empty)"
      empty-text="所选时间范围内无行为事件（空结果）"
      @retry="trendRes.load()"
    >
      <div class="filter-row">
        <label>开始日期 <input type="date" v-model="fromVal" /></label>
        <label>结束日期 <input type="date" v-model="toVal" /></label>
        <button class="act" :disabled="trendRes.loading.value" @click="trendRes.load()">查询</button>
      </div>
      <div class="sub-note" v-if="trendDayCount > 0 && trendDayCount <= 1">
        数据积累中：当前时间范围内仅有 {{ trendDayCount }} 天的事件数据，趋势折线为单点/单日形态属正常现象，随行为积累会逐步展开。
      </div>
      <EChart :option="trendOption" height="320px" />
    </ChartCard>

    <!-- C8 -->
    <ChartCard
      title="C8 · 全局兴趣状态聚合（当前态，非时间序列）"
      note="口径：GET /api/admin/interest-overview 全局聚合（无单用户画像/行为明细）；t_user_interest 每用户仅一行当前态，不存在历史兴趣快照（GAP-2），本图不得解读为兴趣变化趋势。"
      :time="interestRes.data.value ? `数据更新时间（MAX last_recalculated_at）：${fmtTime(interestRes.data.value.data_updated_at)}　·　数据生成时间：${fmtTime(interestRes.data.value.generated_at)}` : ''"
      :loading="interestRes.loading.value" :error="interestErr" :empty="!!(interestRes.data.value && interestRes.data.value.empty)"
      empty-text="暂无兴趣状态数据（空结果）"
      @retry="interestRes.load()"
    >
      <div class="grid g4 kpi-strip" v-if="interestRes.data.value">
        <div class="kpi"><span>全局有效收藏总数</span><b>{{ fmtNum(interestRes.data.value.effective_favorites_total) }}</b></div>
        <div class="kpi"><span>全局有效评分总数</span><b>{{ fmtNum(interestRes.data.value.effective_ratings_total) }}</b></div>
        <div class="kpi"><span>有状态用户数</span><b>{{ fmtNum(interestRes.data.value.state_users) }}</b></div>
        <div class="kpi"><span>兴趣用户数（state_version 计数）</span><b>{{ fmtNum(interestRes.data.value.state_version?.count) }}</b></div>
      </div>
      <div class="grid g2">
        <div>
          <div class="sub-title">兴趣状态版本分布（state_version 分桶，min {{ interestRes.data.value?.state_version?.min ?? '—' }} / max {{ interestRes.data.value?.state_version?.max ?? '—' }}）</div>
          <EChart :option="histOption" height="260px" />
        </div>
        <div>
          <div class="sub-title">兴趣来源分布（interest_source）</div>
          <EChart :option="sourceOption" height="260px" />
        </div>
      </div>
      <div class="sub-note" v-if="profileStatus && profileStatus.empty">
        profile_status 分布：{{ profileStatus.note }}（null 行数 {{ profileStatus.null_rows }}）——按空态如实展示，不虚构分布。
      </div>
      <template #footer>
        <div class="sub-note" v-if="interestRes.data.value">{{ interestRes.data.value.scope_note }}</div>
      </template>
    </ChartCard>
  </div>
</template>

<style scoped>
.filter-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 8px; font-size: 13px; color: #44546b; }
.filter-row input { margin-left: 4px; }
.sub-note { color: #67748e; font-size: 12px; line-height: 1.6; margin-top: 6px; }
.sub-title { color: #44546b; font-size: 13px; font-weight: 600; margin: 6px 0 2px; }
.eff-title { color: #44546b; font-size: 12px; font-weight: 600; margin-bottom: 6px; }
.eff-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 8px; }
.eff-item { background: #f8fafd; border: 1px solid #e3eaf4; border-radius: 8px; padding: 8px 10px; display: flex; flex-direction: column; }
.eff-label { color: #67748e; font-size: 12px; }
.eff-item b { color: #16337f; font-size: 20px; font-variant-numeric: tabular-nums; }
.eff-note { color: #8a97ab; font-size: 11px; }
.kpi-strip { margin-bottom: 10px; }
.kpi { background: #f8fafd; border: 1px solid #e3eaf4; border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; }
.kpi span { color: #67748e; font-size: 12px; }
.kpi b { color: #16337f; font-size: 22px; font-variant-numeric: tabular-nums; }
</style>
