<script setup>
import { onMounted } from 'vue';
import { refreshAuth } from './store/auth.js';

// 会话身份在应用启动时读取一次（后续由各页面/布局按需刷新）
onMounted(refreshAuth);
</script>

<template>
  <!-- /admin/* 由 AdminLayout 接管；其余为阶段 B 统一用户端 UserLayout -->
  <router-view />
</template>

<style>
:root {
  font-family: system-ui, 'Microsoft YaHei', sans-serif;
  color: #172033; background: #f3f6fa; font-size: 15px; line-height: 1.6;
  --line: #d6deea; --brand: #1d4ed8; --brand-dark: #16337f;
}
* { box-sizing: border-box; }
body { margin: 0; }
.topbar { background: linear-gradient(135deg, var(--brand-dark), var(--brand)); color: #fff; padding: 22px clamp(16px, 4vw, 48px); display: flex; justify-content: space-between; align-items: center; gap: 16px; }
.userbox { display: flex; align-items: center; gap: 10px; flex-shrink: 0; }
.userbox .uname { font-size: 14px; opacity: .95; }
.userbox .logout { background: rgba(255,255,255,.18); border: 1px solid rgba(255,255,255,.45); }
.userbox .admin-entry { background: #fff; color: var(--brand-dark); font-weight: 600; }
.topbar h1 { margin: 0; font-size: clamp(19px, 3vw, 27px); }
.topbar p { margin: 4px 0 0; opacity: .85; font-size: 13px; }
.tabs { display: flex; flex-wrap: wrap; gap: 6px; padding: 10px clamp(16px, 4vw, 48px); background: #fff; border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 5; }
.tabs button { padding: 8px 14px; border: 1px solid var(--line); border-radius: 8px; background: #fff; color: #334; font: inherit; cursor: pointer; }
.tabs button.on { background: var(--brand); border-color: var(--brand); color: #fff; }
main { max-width: 1180px; margin: 20px auto; padding: 0 clamp(14px, 3vw, 40px) 40px; }
.foot { text-align: center; color: #67748e; font-size: 12px; padding: 16px; }

.card { background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 18px 20px; margin-bottom: 18px; }
.card h2 { margin: 0 0 4px; font-size: 17px; }
.card .sub { color: #67748e; font-size: 13px; margin: 0 0 14px; }
.grid { display: grid; gap: 14px; }
.g4 { grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); }
.g2 { grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); }
.stat { background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 14px 18px; }
.stat b { display: block; font-size: 24px; color: var(--brand-dark); }
.stat span { color: #67748e; font-size: 13px; }
.plot { width: 100%; height: 340px; }
.plot-sm { width: 100%; height: 260px; }
table { width: 100%; border-collapse: collapse; text-align: left; background: #fff; }
th, td { padding: 9px 10px; border-bottom: 1px solid var(--line); font-size: 14px; }
thead th { color: #445; border-bottom: 2px solid var(--line); font-size: 13px; }
tbody tr:hover { background: #f5f8ff; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.badge { display: inline-block; padding: 1px 9px; border-radius: 999px; font-size: 12px; background: #e7eefc; color: var(--brand-dark); }
.badge.warn { background: #fdf3e3; color: #8a5b00; }
input, select { padding: 8px 12px; border: 1px solid var(--line); border-radius: 8px; font: inherit; min-height: 38px; }
button.act { padding: 8px 18px; background: var(--brand); border: 0; border-radius: 8px; color: #fff; font: inherit; cursor: pointer; }
button.act:disabled { opacity: .6; cursor: wait; }
.status { color: #67748e; font-size: 13px; }
.err { color: #b4231d; font-size: 13px; }
.note { background: #f2f7ff; border: 1px solid #c9dbfa; color: #24457e; border-radius: 10px; padding: 10px 14px; font-size: 13px; margin-bottom: 16px; }
.rec-item { display: flex; gap: 14px; padding: 12px 4px; border-bottom: 1px solid var(--line); }
.rec-item .rank { flex: 0 0 34px; height: 34px; border-radius: 50%; background: var(--brand-dark); color: #fff; display: flex; align-items: center; justify-content: center; font-weight: 600; }
.rec-item h3 { margin: 0; font-size: 15px; }
.rec-item .meta { color: #67748e; font-size: 13px; }
.rec-item .reason { color: #24457e; font-size: 13px; margin-top: 2px; }
</style>
