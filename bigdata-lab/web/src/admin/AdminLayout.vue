<!-- P4-Admin-1 管理员后台独立布局：侧边导航 + 内容区。
     权限检查（体验层）：未登录 → 登录提示；非管理员 → 403 页 + 返回用户端入口。
     真正拦截在后端 require_admin（每次请求实时查库）。 -->
<script setup>
import { computed, onMounted, ref } from 'vue';
import { useRoute } from 'vue-router';
import { auth, refreshAuth, logout } from '../store/auth.js';

const route = useRoute();
const ready = ref(false);

const navItems = [
  { path: '/admin/overview', label: '管理总览' },
  { path: '/admin/data', label: '数据分析' },
  { path: '/admin/behavior', label: '用户行为分析' },
  { path: '/admin/models', label: '推荐模型分析' },
  { path: '/admin/system', label: '系统运行分析' },
];

onMounted(async () => { await refreshAuth(); ready.value = true; });

const isAdmin = computed(() => auth.user?.role === 'admin');
const goUserEnd = () => { location.hash = '#/'; };
</script>

<template>
  <!-- 加载中 -->
  <div v-if="!ready" class="admin-shell"><p class="status">正在校验登录状态…</p></div>

  <!-- 未登录：提示登录（提供返回普通用户端入口；登录在用户端完成后回跳 /#/admin） -->
  <div v-else-if="!auth.user" class="admin-shell">
    <div class="card admin-card">
      <h2>管理员后台需要登录</h2>
      <p class="sub">当前浏览器没有有效的登录会话。</p>
      <p>请前往普通用户端完成登录后再回到本页（会话与角色校验在进入时自动执行）。</p>
      <button class="act" @click="goUserEnd">前往普通用户端登录</button>
    </div>
  </div>

  <!-- 已登录但非管理员：403 提示页 -->
  <div v-else-if="!isAdmin" class="admin-shell">
    <div class="card admin-card">
      <h2>403 · 无权限访问管理员后台</h2>
      <p class="sub">当前账号（{{ auth.user.display_name || auth.user.username }}）不具备管理员角色。</p>
      <p>管理员权限由系统受控运维分配，普通用户无法自助提升。</p>
      <button class="act" @click="goUserEnd">返回普通用户端</button>
    </div>
  </div>

  <!-- 管理员：侧边导航布局 -->
  <div v-else class="admin-shell">
    <aside class="admin-side">
      <div class="brand-sm">
        <b>管理员后台</b>
        <span class="who">{{ auth.user.display_name || auth.user.username }}（admin）</span>
      </div>
      <nav class="admin-nav">
        <router-link v-for="n in navItems" :key="n.path" :to="n.path"
                     class="admin-nav-item" active-class="on">{{ n.label }}</router-link>
      </nav>
      <div class="admin-side-foot">
        <button class="act ghost" @click="goUserEnd">返回普通用户端</button>
        <button class="act ghost" @click="async () => { await logout(); goUserEnd(); }">退出登录</button>
      </div>
    </aside>
    <section class="admin-main">
      <h1 class="admin-title">{{ route.meta.title || '管理总览' }}</h1>
      <router-view />
    </section>
  </div>
</template>

<style scoped>
.admin-shell { display: flex; min-height: 70vh; gap: 0; max-width: 1280px; margin: 20px auto; padding: 0 clamp(14px, 3vw, 40px); }
.admin-side { flex: 0 0 220px; background: #fff; border: 1px solid var(--line); border-radius: 12px; padding: 16px 12px; align-self: flex-start; position: sticky; top: 66px; }
.brand-sm { padding: 6px 10px 14px; border-bottom: 1px solid var(--line); margin-bottom: 10px; display: flex; flex-direction: column; }
.brand-sm b { font-size: 15px; color: var(--brand-dark); }
.brand-sm .who { font-size: 12px; color: #67748e; margin-top: 3px; }
.admin-nav { display: flex; flex-direction: column; gap: 2px; }
.admin-nav-item { padding: 9px 12px; border-radius: 8px; color: #334; text-decoration: none; font-size: 14px; }
.admin-nav-item:hover { background: #f0f5ff; }
.admin-nav-item.on { background: var(--brand); color: #fff; }
.admin-side-foot { margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.admin-main { flex: 1; padding: 0 0 0 22px; min-width: 0; }
.admin-title { margin: 4px 0 16px; font-size: 21px; }
.admin-card { max-width: 560px; margin: 48px auto; }
.act.ghost { background: #fff; color: var(--brand-dark); border: 1px solid var(--line); }
</style>
