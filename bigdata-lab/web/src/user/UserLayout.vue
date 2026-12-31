<script setup>
import { computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { auth, logout } from '../store/auth.js';

const route = useRoute();
const router = useRouter();

const navItems = [
  { path: '/', label: '首页', exact: true },
  { path: '/library', label: '图书库' },
  { path: '/predict/reputation', label: '智能预测', match: '/predict' },
  { path: '/recommend', label: '为我推荐' },
  { path: '/my-books', label: '我的书架' },
];

function isActive(item) {
  if (item.exact) return route.path === '/';
  return route.path.startsWith(item.match || item.path);
}

const displayName = computed(() => auth.user ? (auth.user.display_name || auth.user.username) : '');

async function doLogout() {
  await logout();
  router.push('/');
}
</script>

<template>
  <div class="user-shell">
    <header class="user-head">
      <div class="head-inner">
        <router-link to="/" class="brand" aria-label="BookWise 首页">
          <span class="brand-mark">BW</span>
          <span class="brand-text">
            <b>BookWise</b>
            <small>开放图书评分预测与个性化推荐</small>
          </span>
        </router-link>

        <nav class="user-nav" aria-label="主导航">
          <router-link v-for="n in navItems" :key="n.path" :to="n.path"
                       class="nav-link" :class="{ on: isActive(n) }">{{ n.label }}</router-link>
        </nav>

        <div class="user-actions">
          <template v-if="auth.user">
            <router-link to="/profile" class="user-name" data-testid="user-name"
                         :title="`个人中心 · ${displayName}`">{{ displayName }}</router-link>
            <router-link v-if="auth.user.role === 'admin'" to="/admin/overview"
                         class="btn-admin" data-testid="admin-entry">管理端</router-link>
            <button type="button" class="btn-ghost" data-testid="logout-btn"
                    @click="doLogout">退出登录</button>
          </template>
          <router-link v-else-if="auth.loaded" to="/login" class="btn-login"
                       data-testid="nav-login">登录 / 注册</router-link>
        </div>
      </div>
    </header>

    <main class="user-main">
      <router-view />
    </main>

    <footer class="user-foot">
      <div class="foot-inner">
        <span>BookWise · 开放图书评分预测与个性化推荐系统</span>
        <span>数据来源：Book-Crossing 清洗书目 / Open Library 富化条目 · 大数据综合工程实训</span>
      </div>
    </footer>
  </div>
</template>

<style scoped>
.user-shell {
  --u-bg: #f5efe4;
  --u-paper: #fffdf8;
  --u-paper-2: #fbf6ec;
  --u-ink: #241f1a;
  --u-ink-2: #4b443a;
  --u-muted: #7d7365;
  --u-line: #e3d9c8;
  --u-line-soft: #eee6d8;
  --u-accent: #9a4a31;
  --u-accent-dark: #7a3521;
  --u-accent-soft: #f3e4da;
  --u-sage: #4f6f5e;
  --u-sage-soft: #e7efe9;
  --u-gold: #b08133;
  --u-shadow: 0 10px 30px rgba(60, 44, 28, .07);
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background:
    radial-gradient(1200px 400px at 15% -8%, #fbf3e3 0%, transparent 60%),
    var(--u-bg);
  color: var(--u-ink);
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  line-height: 1.65;
}
.user-head {
  position: sticky; top: 0; z-index: 20;
  background: rgba(255, 253, 248, .92);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--u-line);
}
.head-inner {
  max-width: 1160px; margin: 0 auto;
  padding: 12px clamp(16px, 4vw, 40px);
  display: flex; align-items: center; gap: 22px; flex-wrap: wrap;
}
.brand { display: flex; align-items: center; gap: 10px; text-decoration: none; color: var(--u-ink); flex-shrink: 0; }
.brand-mark {
  width: 36px; height: 36px; border-radius: 10px;
  background: linear-gradient(145deg, var(--u-accent), var(--u-accent-dark));
  color: #fff8ee; font-family: Georgia, 'Times New Roman', serif; font-weight: 700;
  display: inline-flex; align-items: center; justify-content: center; letter-spacing: .5px;
  box-shadow: 0 4px 12px rgba(122, 53, 33, .28);
}
.brand-text { display: flex; flex-direction: column; line-height: 1.2; }
.brand-text b { font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif; font-size: 19px; letter-spacing: .3px; }
.brand-text small { color: var(--u-muted); font-size: 11px; margin-top: 2px; }
.user-nav { display: flex; align-items: center; gap: 4px; flex: 1; min-width: 0; overflow-x: auto; scrollbar-width: none; }
.user-nav::-webkit-scrollbar { display: none; }
.nav-link {
  color: var(--u-ink-2); text-decoration: none; font-size: 14px; padding: 8px 12px;
  border-radius: 999px; white-space: nowrap; transition: background .15s, color .15s;
}
.nav-link:hover { background: var(--u-paper-2); color: var(--u-ink); }
.nav-link.on { background: var(--u-accent-soft); color: var(--u-accent-dark); font-weight: 600; }
.user-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.user-name {
  font-size: 13px; color: var(--u-ink-2); text-decoration: none; max-width: 150px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.user-name:hover { color: var(--u-accent); }
.btn-login, .btn-admin, .btn-ghost {
  display: inline-flex; align-items: center; justify-content: center;
  padding: 7px 14px; border-radius: 999px; font-size: 13px; cursor: pointer;
  text-decoration: none; white-space: nowrap; font-family: inherit;
  border: 1px solid transparent; transition: all .15s;
}
.btn-login { background: var(--u-accent); color: #fff9f0; border-color: var(--u-accent); }
.btn-login:hover { background: var(--u-accent-dark); }
.btn-admin { background: var(--u-sage-soft); color: var(--u-sage); border-color: #cfdfd4; font-weight: 600; }
.btn-admin:hover { background: #dcebe2; }
.btn-ghost { background: transparent; color: var(--u-muted); border-color: var(--u-line); }
.btn-ghost:hover { color: var(--u-ink); border-color: #cbbfa9; }
.user-main {
  flex: 1; width: 100%; max-width: 1160px; margin: 0 auto;
  padding: 28px clamp(16px, 4vw, 40px) 64px;
}
.user-foot { border-top: 1px solid var(--u-line); background: var(--u-paper); }
.foot-inner {
  max-width: 1160px; margin: 0 auto; padding: 18px clamp(16px, 4vw, 40px);
  display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap;
  color: var(--u-muted); font-size: 12px;
}
@media (max-width: 860px) {
  .head-inner { gap: 10px 14px; padding-top: 10px; padding-bottom: 10px; }
  .brand-text small { display: none; }
  .user-nav { order: 3; flex-basis: 100%; }
  .user-actions { margin-left: auto; }
  .user-main { padding-top: 20px; }
}
</style>
