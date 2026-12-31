<script setup>
import { ref, onMounted, computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import DashboardView from './components/DashboardView.vue';
import BooksView from './components/BooksView.vue';
import PredictView from './components/PredictView.vue';
import RecommendView from './components/RecommendView.vue';
import ProfileView from './components/ProfileView.vue';
import ReplayView from './components/ReplayView.vue';
import ModelsView from './components/ModelsView.vue';
import AboutView from './components/AboutView.vue';
import AuthView from './components/AuthView.vue';
import AdminLayout from './admin/AdminLayout.vue';
import { auth, refreshAuth, logout } from './store/auth.js';

const tabs = [
  { id: 'dashboard', label: '数据大屏', comp: DashboardView, auth: false },
  { id: 'books', label: '书目检索与画像', comp: BooksView, auth: false },
  { id: 'predict', label: '评分预测排序', comp: PredictView, auth: false },
  { id: 'recommend', label: '个性化推荐', comp: RecommendView, auth: false },
  { id: 'profile', label: '用户兴趣引导', comp: ProfileView, auth: false },
  { id: 'replay', label: '回放实时监测', comp: ReplayView, auth: false },
  { id: 'models', label: '模型分析', comp: ModelsView, auth: false },
  { id: 'about', label: '系统说明', comp: AboutView, auth: false },
];
const active = ref('dashboard');
const route = useRoute();
const router = useRouter();
onMounted(refreshAuth);
// P4-Admin-1：/#/admin/* 由独立布局接管，普通用户端 Tab 机制保持不动
const isAdminRoute = computed(() => route.path.startsWith('/admin'));
</script>

<template>
  <!-- 管理员端：独立布局整页接管 -->
  <router-view v-if="isAdminRoute" />
  <!-- 普通用户端（原有 Tab 机制，保持不动） -->
  <template v-else>
  <header class="topbar">
    <div class="brand">
      <h1>开放图书评分预测与个性化推荐系统</h1>
      <p>采集 → 清洗 → 建模 → 服务 · 大数据综合工程实训</p>
    </div>
    <div class="userbox">
      <template v-if="auth.user">
        <span class="uname">{{ auth.user.display_name || auth.user.username }}</span>
        <button v-if="auth.user.role === 'admin'" class="act admin-entry" data-testid="admin-entry"
                @click="router.push('/admin/overview')">管理端</button>
        <button class="act logout" @click="logout">退出登录</button>
      </template>
      <button v-else class="act" @click="active = 'auth'">登录 / 注册</button>
    </div>
  </header>
  <nav class="tabs" role="tablist">
    <button v-for="t in tabs" :key="t.id" role="tab" :aria-selected="active === t.id"
            :class="{ on: active === t.id }" @click="active = t.id">{{ t.label }}</button>
    <button v-if="!auth.user" role="tab" :aria-selected="active === 'auth'"
            :class="{ on: active === 'auth' }" @click="active = 'auth'">登录 / 注册</button>
  </nav>
  <main>
    <AuthView v-if="active === 'auth' && !auth.user" />
    <component v-else-if="tabs.find(t => t.id === active)" :is="tabs.find(t => t.id === active).comp" />
  </main>
  <footer class="foot">回放监测数据为历史事件回放 · 模拟时间（每 1000 条评分推进 1 个模拟秒）</footer>
  </template>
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
