<!-- P4-Admin-3/4 推荐模型分析（C9 历史离线模型评估总表、C10 动态语义 vs 热门基线、
     C11 模型登记状态一览、C13 推荐来源构成；P1：C12 推荐目录覆盖）
     数据源：GET /api/admin/models/eval-summary、/models/dynamic-eval、/models/registry、
     /rec/source-composition（真实接口，无模拟数据）。
     口径红线：
     - C9 按 task_type 分组，指标禁止跨组比较；仅同组同协议模型可同图。
     - C10 动态语义离线 Hit@20 低于热门基线，如实呈现（不得写「优于基线/已上线可用」），
       并与登记表 online_usable=0 并列印证。
     - C11 登记状态 ≠ 推荐效果（页脚固定说明）。
     - C13 语义个性化与热门回退分开展示，热门回退绝不并入语义个性化。 -->
<script setup>
import { computed, ref } from 'vue';
import { useAdminResource } from './useAdminResource.js';
import { describeAdminError } from './api.js';
import { fmtNum, fmtPct, fmtTime, fmtDate } from './format.js';
import { GRID, AXIS_LINE, SPLIT_LINE, LABEL_STYLE, PALETTE } from './chartBase.js';
import ChartCard from './components/ChartCard.vue';
import EChart from './components/EChart.vue';

const evalRes = useAdminResource('/models/eval-summary');
const dynRes = useAdminResource('/models/dynamic-eval');
const regRes = useAdminResource('/models/registry');
const srcRes = useAdminResource('/rec/source-composition');

const evalErr = computed(() => (evalRes.error.value ? describeAdminError(evalRes.error.value) : ''));
const dynErr = computed(() => (dynRes.error.value ? describeAdminError(dynRes.error.value) : ''));
const regErr = computed(() => (regRes.error.value ? describeAdminError(regRes.error.value) : ''));
const srcErr = computed(() => (srcRes.error.value ? describeAdminError(srcRes.error.value) : ''));

const SHORT = {
  'rating.bias': 'Bias Model', 'rating.ncf_neumf': 'NCF NeuMF',
  'book_quality.ridge_b': 'Ridge-B(阶段二)', 'book_quality.mlp_b': 'MLP-B(阶段二)',
  'book_quality.ridge_e1_strict': 'Ridge-E1(结构化)', 'book_quality.ridge_e2_tfidf': 'Ridge-E2(+TF-IDF)',
  'book_quality.mlp_e1_strict': 'MLP-E1(结构化)', 'book_quality.mlp_e2m_tfidf_svd': 'MLP-E2(+TFIDF-SVD)',
  'rec.lightgcn': 'LightGCN', 'rec.bpr_mf': 'BPR-MF', 'rec.itemknn': 'ItemKNN', 'rec.popularity': 'Popularity',
  'rec.mcclk_e1': 'MCCLK-E1', 'rec.mcclk_e2': 'MCCLK-E2', 'rec.mcclk_e4': 'MCCLK-E4', 'rec.mcclk_e5': 'MCCLK-E5',
};
const shortName = (id) => SHORT[id] || id;

// ---------------- C9 ----------------
const groups = computed(() => (evalRes.data.value && evalRes.data.value.by_task_type) || {});

// 从模型 metrics 中提取测试集指标对象（不同实验的键名不同，实测：test / test_warm_user / stage5_test）
function extractTest(m) {
  const mt = m.metrics || {};
  for (const k of ['test', 'test_warm_user', 'stage5_test']) {
    const t = mt[k];
    if (t && typeof t === 'object' && Object.keys(t).length) {
      return { splitKey: k, vals: t };
    }
  }
  return null;
}
function rowsOf(taskType) {
  return (groups.value[taskType] || []).map((m) => {
    const t = extractTest(m);
    return {
      id: m.model_id, name: shortName(m.model_id), version: m.version,
      extraction: t,
      status: m.metrics_status,
    };
  });
}
const ratingRows = computed(() => rowsOf('rating_prediction'));
const bqRows = computed(() => rowsOf('book_quality_regression'));
const topkRows = computed(() => rowsOf('topk_recommendation'));

// 有同协议测试指标的 topk 模型（排除不同协议/无测试指标的模型）
const topkComparable = computed(() => topkRows.value.filter((r) => r.extraction && r.extraction.vals['Recall@20'] !== undefined));
const excludedModels = computed(() => {
  const out = [];
  const tasks = ['rating_prediction', 'book_quality_regression', 'topk_recommendation'];
  tasks.forEach((tt) => {
    (groups.value[tt] || []).forEach((m) => {
      const has = extractTest(m);
      if (!has) out.push({ id: m.model_id, task: tt, reason: m.model_id === 'rec.semantic_dynamic' ? '动态留一协议（单独见 C10）' : m.model_id === 'strategy.e3_hybrid' ? '混合策略不同协议' : m.model_id === 'rec.semantic_p2_top20' ? '静态产出统计（无同协议测试指标）' : '无可比测试指标' });
    });
  });
  Object.keys(groups.value).forEach((tt) => {
    if (!tasks.includes(tt)) (groups.value[tt] || []).forEach((m) => out.push({ id: m.model_id, task: tt, reason: '资产/编码类，无评估指标' }));
  });
  return out;
});

function barOption(rows, metricKey, unitLabel, color, isLowerBetter = false) {
  const valid = rows.filter((r) => r.extraction && Number.isFinite(Number(r.extraction.vals[metricKey])));
  return {
    grid: { ...GRID, left: 60, right: 24, top: 30, bottom: 46 },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const p = ps[0];
        const r = valid[p.dataIndex];
        return `${r.name}（${r.version}）<br/>${metricKey}：${Number(p.value).toFixed(4)}${isLowerBetter ? '（越低越好）' : ''}`;
      },
    },
    xAxis: { type: 'category', data: valid.map((r) => r.name), axisLine: AXIS_LINE, axisLabel: { ...LABEL_STYLE, interval: 0, rotate: valid.length > 5 ? 20 : 0 } },
    yAxis: { type: 'value', name: unitLabel, nameTextStyle: LABEL_STYLE, scale: false, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: { ...LABEL_STYLE, formatter: (v) => Number(v).toFixed(2) } },
    series: [{
      type: 'bar', barMaxWidth: 32, data: valid.map((r) => Number(r.extraction.vals[metricKey])),
      itemStyle: { color, borderRadius: [4, 4, 0, 0] },
      label: { show: true, position: 'top', color: '#5b6b85', fontSize: 11, formatter: (p) => Number(p.value).toFixed(3) },
    }],
  };
}
const ratingChart = computed(() => barOption(ratingRows.value, 'MAE', '测试集 MAE（越低越好）', PALETTE[0], true));
const bqChart = computed(() => barOption(bqRows.value, 'MAE', '测试集 MAE（越低越好）', PALETTE[4], true));

const topkOption = computed(() => {
  const rows = topkComparable.value;
  return {
    grid: { ...GRID, left: 56, right: 24, top: 52, bottom: 58 },
    legend: { top: 0, left: 0, itemWidth: 12, itemHeight: 10, textStyle: LABEL_STYLE },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const r = rows[ps[0].dataIndex];
        return `${r.name}（${r.version}）<br/>` + ps.map((p) => `${p.seriesName}：${Number(p.value).toFixed(4)}`).join('<br/>');
      },
    },
    xAxis: { type: 'category', data: rows.map((r) => r.name), axisLine: AXIS_LINE, axisLabel: { ...LABEL_STYLE, interval: 0, rotate: 18 } },
    yAxis: { type: 'value', name: '指标值', nameTextStyle: LABEL_STYLE, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: { ...LABEL_STYLE, formatter: (v) => Number(v).toFixed(2) } },
    series: [
      { name: 'Recall@20', type: 'bar', barMaxWidth: 22, data: rows.map((r) => Number(r.extraction.vals['Recall@20'])), itemStyle: { color: PALETTE[0], borderRadius: [3, 3, 0, 0] } },
      { name: 'NDCG@20', type: 'bar', barMaxWidth: 22, data: rows.map((r) => Number(r.extraction.vals['NDCG@20'] ?? 0)), itemStyle: { color: PALETTE[2], borderRadius: [3, 3, 0, 0] } },
    ],
  };
});

// ---------------- C10 ----------------
const dyn = computed(() => dynRes.data.value || null);
const dynBadge = computed(() => {
  const v = dyn.value && dyn.value.verdict;
  return v && v.pass ? null : '未达热门基线（verdict.pass = false）';
});
const dynOption = computed(() => {
  const d = (dyn.value && dyn.value.dynamic_semantic) || {};
  const p = (dyn.value && dyn.value.popularity_baseline) || {};
  const cats = ['Hit@20', 'Precision@20', 'MRR@20'];
  return {
    grid: { ...GRID, left: 56, right: 24, top: 56, bottom: 36 },
    legend: { top: 0, right: 0, itemWidth: 12, itemHeight: 10, textStyle: LABEL_STYLE },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => ps.map((x) => `${x.seriesName} ${x.axisValue}：${Number(x.value).toFixed(4)}`).join('<br/>'),
    },
    xAxis: { type: 'category', data: cats, axisLine: AXIS_LINE, axisLabel: LABEL_STYLE },
    yAxis: { type: 'value', name: '指标值', nameTextStyle: LABEL_STYLE, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: { ...LABEL_STYLE, formatter: (v) => Number(v).toFixed(2) } },
    series: [
      { name: '动态语义推荐（dynamic_semantic）', type: 'bar', barMaxWidth: 36, data: [d.hit_rate_at_k ?? 0, d.precision_at_k ?? 0, d.mrr_at_k ?? 0], itemStyle: { color: PALETTE[0], borderRadius: [4, 4, 0, 0] }, label: { show: true, position: 'top', fontSize: 11, color: '#5b6b85', formatter: (x) => Number(x.value).toFixed(3) } },
      { name: '热门基线（popularity_baseline）', type: 'bar', barMaxWidth: 36, data: [p.hit_rate_at_k ?? 0, p.precision_at_k ?? 0, p.mrr_at_k ?? 0], itemStyle: { color: PALETTE[3], borderRadius: [4, 4, 0, 0] }, label: { show: true, position: 'top', fontSize: 11, color: '#5b6b85', formatter: (x) => Number(x.value).toFixed(3) } },
    ],
  };
});
const dynRegRow = computed(() => {
  const list = (regRes.data.value && regRes.data.value.registry) || [];
  return list.find((r) => r.model_id === 'rec.semantic_dynamic') || null;
});

// ---------------- C11 ----------------
const taskFilter = ref('');
const expanded = ref(null);
const registryAll = computed(() => (regRes.data.value && regRes.data.value.registry) || []);
const taskTypes = computed(() => Array.from(new Set(registryAll.value.map((r) => r.task_type))).sort());
const registryRows = computed(() => (taskFilter.value ? registryAll.value.filter((r) => r.task_type === taskFilter.value) : registryAll.value));
const eventsOf = (modelId) => (regRes.data.value && regRes.data.value.events_by_model && regRes.data.value.events_by_model[modelId]) || [];
function toggle(modelId) { expanded.value = expanded.value === modelId ? null : modelId; }

// ---------------- C13 ----------------
const src = computed(() => srcRes.data.value || null);
const srcDonut = computed(() => {
  const c = (src.value && src.value.classified) || {};
  const semi = Number(c.semantic_personalized_items ?? 0);
  const fb = Number(c.popular_fallback_items ?? 0);
  return {
    tooltip: { trigger: 'item', formatter: (p) => `${p.name}<br/>条目数：${fmtNum(p.value)}（${p.percent}%）` },
    legend: { bottom: 0, itemWidth: 12, itemHeight: 10, textStyle: LABEL_STYLE },
    series: [{
      type: 'pie', radius: ['46%', '70%'], center: ['50%', '44%'],
      label: { formatter: '{b}\n{c} 条（{d}%）', fontSize: 12 },
      data: [
        { name: '语义个性化', value: semi, itemStyle: { color: PALETTE[0] } },
        { name: '热门回退', value: fb, itemStyle: { color: PALETTE[3] } },
      ],
    }],
  };
});
const srcBatchOption = computed(() => {
  const rows = (src.value && src.value.batch_level) || [];
  return {
    // 类别名较长（candidate_source / recommendation_type），用横向条形避免 x 轴标签重叠
    grid: { left: 12, right: 46, top: 16, bottom: 24, containLabel: true },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const r = rows[ps[0].dataIndex];
        return `${r.candidate_source} / ${r.recommendation_type}<br/>批次数：${fmtNum(r.batches)}<br/>条目数：${fmtNum(r.items)}`;
      },
    },
    xAxis: { type: 'value', name: '批次数', nameTextStyle: LABEL_STYLE, minInterval: 1, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: LABEL_STYLE },
    yAxis: {
      type: 'category', inverse: true,
      data: rows.map((r) => `${r.candidate_source}\n/ ${r.recommendation_type}`),
      axisLine: AXIS_LINE, axisTick: { show: false }, axisLabel: { ...LABEL_STYLE, fontSize: 11, lineHeight: 14 },
    },
    series: [{
      type: 'bar', barMaxWidth: 24,
      data: rows.map((r) => ({
        value: r.batches,
        itemStyle: { color: r.candidate_source === 'popular_fallback' ? PALETTE[3] : PALETTE[0], borderRadius: [0, 4, 4, 0] },
      })),
      label: { show: true, position: 'right', color: '#44546b', fontSize: 12 },
    }],
  };
});
const fallbackRows = computed(() => ((src.value && src.value.item_level_personalized) || []).filter((r) => r.is_fallback || r.candidate_source === 'popular_fallback'));
// ---------------- C12 推荐目录覆盖（P1） ----------------
const covRes = useAdminResource('/rec/coverage');
const cov = computed(() => covRes.data.value || null);
const covErr = computed(() => (covRes.error.value ? describeAdminError(covRes.error.value) : ''));
const COV_GROUP = {
  'rec.semantic_dynamic': '动态语义推荐（semantic_dynamic）',
  'rec.popularity': 'Popularity 全量批（popularity）',
  'rec.semantic_p2_top20': '语义静态 Top-20（semantic_static）',
};
const covRows = computed(() => {
  const g = (covRes.data.value && covRes.data.value.groups) || {};
  const order = ['rec.semantic_dynamic', 'rec.popularity', 'rec.semantic_p2_top20'];
  const keys = order.filter((k) => g[k]).concat(Object.keys(g).filter((k) => !order.includes(k)));
  return keys.map((k) => {
    const r = g[k] || {};
    return {
      id: k, name: COV_GROUP[k] || k, ...r,
      ucov: (r.user_coverage_ratio === null || r.user_coverage_ratio === undefined)
        ? '—（不定义）' : fmtPct(r.user_coverage_ratio, 1),
      color: k === 'rec.semantic_dynamic' ? PALETTE[0] : (k === 'rec.popularity' ? PALETTE[3] : PALETTE[2]),
    };
  });
});
const covOption = computed(() => {
  const rows = covRows.value;
  return {
    grid: { ...GRID, left: 190, right: 80, top: 18, bottom: 26 },
    tooltip: {
      trigger: 'axis', axisPointer: { type: 'shadow' },
      formatter: (ps) => {
        const r = rows[ps[0].dataIndex];
        return `${r.name}<br/>distinct_books：${fmtNum(r.distinct_books)}<br/>批次：${fmtNum(r.batches)} · 条目：${fmtNum(r.items)} · 用户：${fmtNum(r.users)}<br/>图书覆盖率：—（不可算，GAP-6）`;
      },
    },
    xAxis: { type: 'value', minInterval: 1, axisLine: AXIS_LINE, splitLine: SPLIT_LINE, axisLabel: { ...LABEL_STYLE, formatter: (v) => fmtNum(v) } },
    yAxis: { type: 'category', inverse: true, data: rows.map((r) => r.name), axisLine: AXIS_LINE, axisTick: { show: false }, axisLabel: { ...LABEL_STYLE, fontSize: 12 } },
    series: [{
      type: 'bar', barMaxWidth: 26,
      data: rows.map((r) => ({ value: r.distinct_books, itemStyle: { color: r.color, borderRadius: [0, 4, 4, 0] } })),
      label: { show: true, position: 'right', color: '#44546b', fontSize: 12, formatter: (p) => fmtNum(p.value) },
    }],
  };
});
</script>

<template>
  <div class="admin-page" data-page="models">
    <!-- ============ C9 ============ -->
    <section class="card c9-card">
      <h3 class="sec-title">C9 · 历史离线模型评估总表（按 task_type 分组）</h3>
      <p class="sec-note">
        口径：数字来自 t_model_registry 登记的评估文件（离线静态快照）；按 task_type 分组，<b>指标不可跨组比较</b>；
        同组内为同数据集/同划分/同协议的测试集成绩。评估资产生成时间：{{ evalRes.data.value?.asset_generated_at ? fmtTime(evalRes.data.value.asset_generated_at) : '—' }}。
      </p>

      <div v-if="evalErr" class="err-box">
        <span>{{ evalErr }}</span>
        <button class="act small" @click="evalRes.load()">重试</button>
      </div>
      <div v-else-if="!evalRes.data.value" class="load-box">评估数据加载中…</div>

      <template v-else>
        <!-- 组 A：评分预测 -->
        <div class="grp">
          <h4 class="grp-title">分组 A · 评分预测（task_type = rating_prediction）</h4>
          <p class="grp-note">指标：测试集 MAE / RMSE / R²。数据集：BX 显式评分阶段四 70/15/15 用户内划分。指标越低越好（R² 越高越好）。</p>
          <div class="grid g2">
            <EChart :option="ratingChart" height="240px" />
            <table class="mini-table">
              <thead><tr><th>模型</th><th>版本</th><th class="num">Test MAE</th><th class="num">RMSE</th><th class="num">R²</th></tr></thead>
              <tbody>
                <tr v-for="r in ratingRows" :key="r.id">
                  <td>{{ r.name }}</td>
                  <td class="ver">{{ r.version }}</td>
                  <td class="num">{{ r.extraction ? Number(r.extraction.vals.MAE).toFixed(4) : '—' }}</td>
                  <td class="num">{{ r.extraction ? Number(r.extraction.vals.RMSE).toFixed(4) : '—' }}</td>
                  <td class="num">{{ r.extraction ? Number(r.extraction.vals.R2).toFixed(4) : '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 组 B：书级口碑回归 -->
        <div class="grp">
          <h4 class="grp-title">分组 B · 书级口碑回归（task_type = book_quality_regression）</h4>
          <p class="grp-note">指标：测试集 MAE / RMSE / R²（阶段二/三书级口碑预测，与分组 A 的评分预测任务目标不同，不可与 A 组横比）。</p>
          <div class="grid g2">
            <EChart :option="bqChart" height="260px" />
            <table class="mini-table">
              <thead><tr><th>模型</th><th>版本</th><th class="num">Test MAE</th><th class="num">RMSE</th><th class="num">R²</th></tr></thead>
              <tbody>
                <tr v-for="r in bqRows" :key="r.id">
                  <td>{{ r.name }}</td>
                  <td class="ver">{{ r.version }}</td>
                  <td class="num">{{ r.extraction ? Number(r.extraction.vals.MAE).toFixed(4) : '—' }}</td>
                  <td class="num">{{ r.extraction ? Number(r.extraction.vals.RMSE).toFixed(4) : '—' }}</td>
                  <td class="num">{{ r.extraction ? Number(r.extraction.vals.R2).toFixed(4) : '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- 组 C：Top-K 推荐 -->
        <div class="grp">
          <h4 class="grp-title">分组 C · Top-K 推荐（task_type = topk_recommendation，同协议同候选池）</h4>
          <p class="grp-note">
            协议：固定候选（每用户 1 个正样本 + 99 个负样本）、warm 用户 5,138 人、Top-20 排序。仅纳入阶段五/阶段六同协议模型的测试集成绩；
            MCCLK-E1/E2/E4/E5 为阶段六消融配置（不同配置同协议）。指标越高越好。
          </p>
          <div class="grid g2">
            <EChart :option="topkOption" height="300px" />
            <table class="mini-table">
              <thead><tr><th>模型</th><th>版本</th><th class="num">Recall@20</th><th class="num">NDCG@20</th><th class="num">MRR@20</th></tr></thead>
              <tbody>
                <tr v-for="r in topkComparable" :key="r.id">
                  <td>{{ r.name }}</td>
                  <td class="ver">{{ r.version }}</td>
                  <td class="num">{{ Number(r.extraction.vals['Recall@20']).toFixed(4) }}</td>
                  <td class="num">{{ Number(r.extraction.vals['NDCG@20'] ?? 0).toFixed(4) }}</td>
                  <td class="num">{{ Number(r.extraction.vals['MRR@20'] ?? 0).toFixed(4) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="excluded" v-if="excludedModels.length">
          <b>未纳入上述对比图的登记模型（协议不同或非评估模型，不虚构指标）：</b>
          <span v-for="e in excludedModels" :key="e.id" class="ex-item">{{ e.id }}（{{ e.reason }}）</span>
        </div>
      </template>
    </section>

    <!-- ============ C10 ============ -->
    <ChartCard
      title="C10 · 动态语义推荐 vs 热门基线（离线评估如实呈现差距）"
      note="口径：p4_5 动态语义离线评估 v2 泄漏修正协议（holdout_positive_v1，eval_users=300，离线代理协议，非真实未来行为）；Hit@20 越低差距越大——本图如实呈现动态语义推荐未达热门基线。"
      :time="dyn ? `评估资产生成时间：${fmtTime(dyn.asset_generated_at)}　·　数据生成时间：${fmtTime(dyn.generated_at)}` : ''"
      :loading="dynRes.loading.value" :error="dynErr" :empty="false"
      @retry="dynRes.load()"
    >
      <template v-if="dyn">
        <div class="verdict-banner" v-if="dynBadge">
          <span class="vb-tag">未达基线</span>
          <span>{{ dynBadge }}：动态语义 Hit@20 = {{ Number(dyn.dynamic_semantic?.hit_rate_at_k).toFixed(4) }}，热门基线 Hit@20 = {{ Number(dyn.popularity_baseline?.hit_rate_at_k).toFixed(4) }}。系统按诚实原则保持 online_usable = 0，线上采用「语义优先 + 热门回退」混合策略并在前端如实标注来源。</span>
        </div>
        <EChart :option="dynOption" height="300px" />
        <div class="dyn-meta">
          <span class="meta-chip">登记状态（t_model_registry，与上图独立并列印证）：
            <b>online_usable = {{ dynRegRow ? dynRegRow.online_usable : '—' }}</b>　
            model_status = <b>{{ dynRegRow ? dynRegRow.model_status : '—' }}</b>　
            evaluation_status = <b>{{ dynRegRow ? dynRegRow.evaluation_status : '—' }}</b>
          </span>
          <span class="meta-chip">协议：{{ dyn.protocol?.name }}（eval_users={{ dyn.protocol?.eval_users }}，top_k={{ dyn.protocol?.top_k }}）</span>
        </div>
      </template>
    </ChartCard>

    <!-- ============ C11 ============ -->
    <section class="card" data-block="registry">
      <h3 class="sec-title">C11 · 模型资产登记状态一览（{{ registryAll.length }} 条）</h3>
      <p class="sec-note">
        口径：t_model_registry 当前态（脱敏：哈希仅展示前 12 位）+ t_model_registry_event 最近 500 条状态事件；点「事件」展开单模型事件流。
        登记状态只说明资产登记/评估/部署约束，<b>不代表推荐效果</b>（效果见 C9 / C10）。
      </p>
      <div v-if="regErr" class="err-box">
        <span>{{ regErr }}</span>
        <button class="act small" @click="regRes.load()">重试</button>
      </div>
      <div v-else-if="!regRes.data.value" class="load-box">登记数据加载中…</div>
      <template v-else>
        <div class="filter-row">
          <label>task_type 筛选
            <select v-model="taskFilter">
              <option value="">全部（{{ registryAll.length }}）</option>
              <option v-for="t in taskTypes" :key="t" :value="t">{{ t }}</option>
            </select>
          </label>
          <span class="status">当前显示 {{ registryRows.length }} 条；online_usable 全为 0 如实展示</span>
        </div>
        <div class="table-wrap">
          <table class="reg-table">
            <thead>
              <tr>
                <th>model_id</th><th>模型名称</th><th>task_type</th><th>model_status</th>
                <th>evaluation_status</th><th class="num">online_usable</th><th>sha256 前缀</th><th>事件</th>
              </tr>
            </thead>
            <tbody>
              <template v-for="r in registryRows" :key="r.model_id">
                <tr>
                  <td class="mono">{{ r.model_id }}</td>
                  <td>{{ r.model_name }}</td>
                  <td class="ver">{{ r.task_type }}</td>
                  <td><span class="st-badge" :class="r.model_status">{{ r.model_status }}</span></td>
                  <td>{{ r.evaluation_status }}</td>
                  <td class="num"><b :class="{ zero: r.online_usable === 0 }">{{ r.online_usable }}</b></td>
                  <td class="mono">{{ r.checkpoint_sha256 || '—' }}</td>
                  <td><button class="act small ghost" @click="toggle(r.model_id)">{{ expanded === r.model_id ? '收起' : `事件(${eventsOf(r.model_id).length})` }}</button></td>
                </tr>
                <tr v-if="expanded === r.model_id" class="ev-row">
                  <td colspan="8">
                    <div v-if="!eventsOf(r.model_id).length" class="status">该模型暂无登记事件记录。</div>
                    <table v-else class="mini-table ev-table">
                      <thead><tr><th>时间</th><th>事件</th><th>状态变化</th><th>版本</th></tr></thead>
                      <tbody>
                        <tr v-for="(e, i) in eventsOf(r.model_id)" :key="i">
                          <td>{{ fmtTime(e.created_at) }}</td>
                          <td>{{ e.event_type }}</td>
                          <td>{{ e.from_status || '—' }} → {{ e.to_status || '—' }}</td>
                          <td class="ver">{{ e.version }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
        <p class="foot-note">登记状态 ≠ 推荐效果，效果见 C9 / C10。</p>
      </template>
    </section>

    <!-- ============ C13 ============ -->
    <ChartCard
      title="C13 · 推荐来源构成（语义个性化 vs 热门回退）"
      note="口径：批次级 candidate_source × recommendation_type；条目级仅 recommendation_type='personalized' 批次。语义个性化 = candidate_source='dynamic_semantic' AND is_fallback=0；热门回退 = candidate_source='popular_fallback' OR is_fallback=1。热门回退绝不并入语义个性化。接口为全量累计聚合（无按日拆分），故以累计环形图 + 批次视图呈现。"
      :time="src ? `数据生成时间：${fmtTime(src.generated_at)}` : ''"
      :loading="srcRes.loading.value" :error="srcErr" :empty="!!(src && src.empty)"
      empty-text="暂无推荐批次（空结果）"
      @retry="srcRes.load()"
    >
      <template v-if="src">
        <div class="grid g2">
          <div>
            <div class="sub-title">动态推荐条目来源（个人化批次，累计）</div>
            <EChart :option="srcDonut" height="280px" />
          </div>
          <div>
            <div class="sub-title">推荐批次来源（全部 recommendation_type，批次数）</div>
            <EChart :option="srcBatchOption" height="280px" />
          </div>
        </div>
        <div v-if="fallbackRows.length" class="fb-table">
          <div class="sub-title">热门回退明细（fallback_reason）</div>
          <table class="mini-table">
            <thead><tr><th>candidate_source</th><th>is_fallback</th><th>fallback_reason</th><th class="num">条目数</th></tr></thead>
            <tbody>
              <tr v-for="(r, i) in fallbackRows" :key="i">
                <td>{{ r.candidate_source }}</td><td>{{ r.is_fallback }}</td>
                <td class="mono">{{ r.fallback_reason }}</td><td class="num">{{ fmtNum(r.count) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="foot-note">{{ src.classification_rule }}</p>
      </template>
    </ChartCard>

    <!-- ============ C12 ============ -->
    <ChartCard
      title="C12 · 推荐目录覆盖（按批次组分别统计，不合并）"
      note="口径：按 t_rec_batch.model_id 分组、不合并（Popularity 大批次会主导合计）；distinct_books = 组内去重 book_id 数（本图用该绝对数，不以条目总数代替）。图书覆盖率（distinct_books ÷ bx_books_clean 270,930）与孤儿条目数当前不可算（GAP-6：t_rec_item.book_id 为 bx_book_id 数字空间，书目表主键为 isbn，无映射表），以「—」展示、不填 0；热门集中度 / Top10 书目占比（帕累托）需逐 book_id TopN 分布，已验收 API 未提供，本阶段不展示、不臆造。覆盖率 ≠ 推荐效果，仅反映目录广度。"
      :time="cov ? `数据时点（computed_at）：${fmtTime(cov.computed_at)}　·　数据生成时间：${fmtTime(cov.generated_at)}　·　${cov.time_range?.note || ''}` : ''"
      :loading="covRes.loading.value" :error="covErr" :empty="!!(cov && (cov.empty || !covRows.length))"
      empty-text="暂无推荐批次覆盖数据（空结果）"
      @retry="covRes.load()"
    >
      <template v-if="cov">
        <div class="sub-title">各组推荐目录去重图书数（distinct_books）</div>
        <EChart :option="covOption" height="230px" />
        <div class="sub-title">分组明细（条目语义不同，不可跨组横比）</div>
        <table class="mini-table">
          <thead>
            <tr><th>模型组</th><th class="num">批次数</th><th class="num">条目数</th><th class="num">用户数</th><th class="num">distinct_books</th><th>用户覆盖率</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in covRows" :key="r.id">
              <td>{{ r.name }}<div class="ver">{{ r.id }}</div></td>
              <td class="num">{{ fmtNum(r.batches) }}</td>
              <td class="num">{{ fmtNum(r.items) }}</td>
              <td class="num">{{ fmtNum(r.users) }}<div class="ver">bx {{ fmtNum(r.users_by_type?.bx_user_id ?? 0) }} / 平台 {{ fmtNum(r.users_by_type?.platform_user_id ?? 0) }}</div></td>
              <td class="num"><b>{{ fmtNum(r.distinct_books) }}</b></td>
              <td>{{ r.ucov }}<div class="ver">图书覆盖率：—（GAP-6）</div></td>
            </tr>
          </tbody>
        </table>
        <p class="foot-note">{{ cov.gap_note }}</p>
        <p class="foot-note">用户覆盖率口径：popularity 与 semantic_static 以 BX 有交互用户全集（LightGCN 训练图 47,020 人，来源登记评估资产）为分母；动态语义为平台+BX 混合空间，比率不定义（如实展示 —）。缓存：{{ cov.cache?.note || '—' }}（ttl={{ cov.cache?.ttl_s }}s）。</p>
      </template>
    </ChartCard>
  </div>
</template>

<style scoped>
.sec-title { margin: 0 0 4px; font-size: 16px; }
.sec-note { color: #67748e; font-size: 13px; margin: 0 0 12px; line-height: 1.6; }
.c9-card { margin-bottom: 18px; }
.grp { border-top: 1px dashed var(--line); padding-top: 12px; margin-top: 12px; }
.grp:first-of-type { border-top: 0; padding-top: 0; margin-top: 0; }
.grp-title { margin: 0 0 3px; font-size: 14px; color: #16337f; }
.grp-note { margin: 0 0 8px; color: #67748e; font-size: 12px; }
.err-box { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; color: #b4231d; background: #fff5f4; border: 1px solid #f3c9c6; border-radius: 8px; padding: 10px 14px; font-size: 13px; }
.load-box { color: #67748e; font-size: 13px; padding: 24px 0; text-align: center; }
.mini-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.c9-card .grid > .mini-table { align-self: start; }
.mini-table th, .mini-table td { padding: 6px 8px; border-bottom: 1px solid var(--line); }
.mini-table .ver { color: #67748e; font-size: 12px; }
.mono { font-family: ui-monospace, Consolas, monospace; font-size: 12px; }
.excluded { margin-top: 12px; font-size: 12px; color: #67748e; line-height: 1.9; }
.ex-item { display: inline-block; background: #f3f5f9; border-radius: 6px; padding: 1px 8px; margin: 0 4px 2px 0; }
.verdict-banner { display: flex; gap: 10px; align-items: flex-start; background: #fff5f4; border: 1px solid #f3c9c6; color: #8f1d18; border-radius: 10px; padding: 10px 14px; font-size: 13px; margin-bottom: 10px; line-height: 1.6; }
.vb-tag { flex: 0 0 auto; background: #b4231d; color: #fff; border-radius: 6px; padding: 1px 8px; font-size: 12px; }
.dyn-meta { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
.meta-chip { background: #f3f5f9; border-radius: 8px; padding: 4px 10px; font-size: 12px; color: #44546b; }
.filter-row { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 8px; font-size: 13px; color: #44546b; }
.table-wrap { overflow-x: auto; }
.reg-table { width: 100%; min-width: 880px; border-collapse: collapse; font-size: 13px; }
.reg-table th, .reg-table td { padding: 7px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
.reg-table td.ver, .reg-table td.mono { white-space: nowrap; }
.reg-table thead th { color: #445; font-size: 12px; border-bottom: 2px solid var(--line); white-space: nowrap; }
.st-badge { display: inline-block; padding: 0 8px; border-radius: 999px; font-size: 12px; background: #eef2f8; color: #44546b; white-space: nowrap; }
.st-badge.experimental { background: #fdf3e3; color: #8a5b00; }
.st-badge.registered, .st-badge.validated { background: #e6f6ee; color: #0b6b45; }
.zero { color: #b4231d; }
.ev-row td { background: #f8fafd; }
.ev-table { background: #fff; }
.act.small.ghost { background: #fff; color: #16337f; border: 1px solid var(--line); padding: 3px 10px; font-size: 12px; }
.foot-note { margin: 10px 0 0; color: #67748e; font-size: 12px; }
.sub-title { color: #44546b; font-size: 13px; font-weight: 600; margin: 4px 0; }
.fb-table { margin-top: 8px; }
</style>
