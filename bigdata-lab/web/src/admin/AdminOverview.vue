<!-- P4-Admin-3 管理总览（C1 系统总览指标卡 ×6）
     数据源：GET /api/admin/overview（真实接口，无模拟数据）。
     口径纪律：成功率 = 已执行终态任务成功率 success/(success+failed)，merged 与
     pending/processing 不计入并单独展示；Worker 只展示最近处理时间（无心跳字段，
     不展示「运行中/已停止」判断）。 -->
<script setup>
import { computed } from 'vue';
import { useAdminResource } from './useAdminResource.js';
import { describeAdminError } from './api.js';
import { fmtNum, fmtPct, fmtTime } from './format.js';

const { data, loading, error, load } = useAdminResource('/overview');
const errMsg = computed(() => (error.value ? describeAdminError(error.value) : ''));
const successRateText = computed(() => {
  if (!data.value) return '—';
  const t = data.value.tasks || {};
  if (t.rate_empty) return '暂无任务';
  const p = fmtPct(t.executed_terminal_success_rate, 1);
  return p === null ? '—' : p;
});
const statusChips = computed(() => {
  const t = (data.value && data.value.tasks) || {};
  return [
    { k: 'success', label: 'success', v: t.success },
    { k: 'failed', label: 'failed', v: t.failed },
    { k: 'merged', label: 'merged', v: t.merged },
    { k: 'pending', label: 'pending', v: t.pending },
    { k: 'processing', label: 'processing', v: t.processing },
  ];
});
const eventSplit = computed(() => {
  const b = (data.value && data.value.behavior_events && data.value.behavior_events.by_user_type) || {};
  return { platform: b.platform_user_id ?? 0, bx: b.bx_user_id ?? 0 };
});
</script>

<template>
  <div class="admin-page" data-page="overview">
    <div v-if="error" class="card err-card">
      <p class="err">数据加载失败：{{ errMsg }}</p>
      <button class="act" @click="load()">重试</button>
    </div>
    <div v-else-if="loading && !data" class="card"><p class="status">正在加载总览指标…</p></div>

    <template v-else-if="data">
      <div class="page-meta">
        统计时间范围：{{ data.time_range?.note || '—' }}　·　数据生成时间（API 响应时刻）：{{ fmtTime(data.generated_at) }}
      </div>

      <div class="grid g4 c1-grid">
        <!-- 1 平台注册用户数 -->
        <div class="card c1-card">
          <span class="c1-label">平台注册用户数</span>
          <b class="c1-num">{{ fmtNum(data.platform_users) }}</b>
          <span class="c1-sub">t_platform_user 平台账户计数（含验收测试账号）</span>
        </div>
        <!-- 2 图书数据总量 -->
        <div class="card c1-card">
          <span class="c1-label">图书数据总量</span>
          <b class="c1-num">{{ fmtNum(data.bx_books) }}</b>
          <span class="c1-sub">bx_books_clean 清洗书目；不含 Open Library 增强记录（独立采集源，见「数据分析」C2）</span>
        </div>
        <!-- 3 用户行为事件总量 -->
        <div class="card c1-card">
          <span class="c1-label">用户行为事件总量</span>
          <b class="c1-num">{{ fmtNum(data.behavior_events?.total) }}</b>
          <span class="c1-sub">平台用户 {{ fmtNum(eventSplit.platform) }} · BX 内部链路 {{ fmtNum(eventSplit.bx) }}</span>
        </div>
        <!-- 4 推荐批次数量 -->
        <div class="card c1-card">
          <span class="c1-label">推荐批次数量</span>
          <b class="c1-num">{{ fmtNum(data.rec_batches) }}</b>
          <span class="c1-sub">t_rec_batch 批次计数；批次 ≠ 任务数（任务见「系统运行分析」）</span>
        </div>
        <!-- 5 已执行终态任务成功率 -->
        <div class="card c1-card">
          <span class="c1-label">已执行终态任务成功率</span>
          <b class="c1-num">{{ successRateText }}</b>
          <span class="c1-sub">success ÷ (success + failed)　·　任务总数 {{ fmtNum(data.tasks?.total) }}</span>
          <div class="chips">
            <span v-for="s in statusChips" :key="s.k" class="chip" :class="s.k">{{ s.label }} {{ fmtNum(s.v) }}</span>
          </div>
          <span class="c1-sub">merged 为正常去重终态、pending/processing 未达终态，均不计入成功率，仅分别展示</span>
        </div>
        <!-- 6 Worker 最近处理任务时间 -->
        <div class="card c1-card">
          <span class="c1-label">Worker 最近处理任务时间</span>
          <b class="c1-num small">{{ fmtTime(data.worker_activity?.last_sent_at) }}</b>
          <span class="c1-sub">最近成功（success）：{{ fmtTime(data.worker_activity?.last_success_at) }}</span>
          <span class="c1-sub">系统无 Worker 心跳字段，仅展示可证实的最近处理时间，不给出「运行中/已停止」判断</span>
          <div class="c1-recent">
            <div class="c1-recent-row" v-for="r in (data.worker_activity?.recent_task_results || []).slice(0, 3)" :key="r.outbox_id">
              <span>#{{ r.outbox_id }}</span>
              <span class="chip" :class="r.status">{{ r.status }}</span>
              <span class="t">{{ fmtTime(r.sent_at) }}</span>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.page-meta { color: #67748e; font-size: 12px; margin-bottom: 10px; }
.c1-grid { grid-template-columns: repeat(auto-fit, minmax(270px, 1fr)); align-items: stretch; }
.c1-card { display: flex; flex-direction: column; gap: 4px; margin-bottom: 18px; }
.c1-label { color: #67748e; font-size: 13px; }
.c1-num { font-size: 26px; color: #16337f; font-variant-numeric: tabular-nums; line-height: 1.25; }
.c1-num.small { font-size: 17px; }
.c1-sub { color: #8a97ab; font-size: 12px; line-height: 1.5; }
.chips { display: flex; flex-wrap: wrap; gap: 4px; margin: 2px 0; }
.chip { display: inline-block; padding: 0 7px; border-radius: 999px; font-size: 11px; background: #eef2f8; color: #44546b; white-space: nowrap; }
.chip.success { background: #e6f6ee; color: #0b6b45; }
.chip.failed { background: #fdeceb; color: #b4231d; }
.chip.merged { background: #eef1f5; color: #667085; }
.chip.pending, .chip.processing { background: #fdf3e3; color: #8a5b00; }
.c1-recent { margin-top: 4px; border-top: 1px dashed var(--line); padding-top: 4px; display: flex; flex-direction: column; gap: 2px; }
.c1-recent-row { display: flex; gap: 6px; align-items: center; font-size: 12px; color: #44546b; }
.c1-recent-row .t { color: #8a97ab; white-space: nowrap; }
.err-card { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
</style>
