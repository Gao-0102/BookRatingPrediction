<script setup>
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { auth, logout } from '../store/auth.js';
import StateBlock from './components/StateBlock.vue';

const router = useRouter();
const isAdmin = computed(() => auth.user?.role === 'admin');

async function doLogout() {
  await logout();
  router.push('/');
}
</script>

<template>
  <div class="profile-page" data-testid="profile-page">
    <header class="head">
      <span class="eyebrow">ACCOUNT</span>
      <h1>个人中心</h1>
      <p class="sub">查看账号信息、管理阅读兴趣与个人书架，或退出登录。</p>
    </header>

    <StateBlock v-if="!auth.loaded" kind="loading" title="正在读取账号信息…" />
    <StateBlock v-else-if="!auth.user" kind="unauth" title="尚未登录"
                text="登录后可查看账号信息、兴趣设置与我的书架。"
                action-label="去登录" @action="router.push('/login')" />

    <template v-else>
      <section class="p-card">
        <h2>账号资料</h2>
        <dl class="info">
          <div><dt>昵称</dt><dd data-testid="profile-display-name">{{ auth.user.display_name || '未设置' }}</dd></div>
          <div><dt>用户名</dt><dd data-testid="profile-username">{{ auth.user.username }}</dd></div>
          <div><dt>平台用户 ID</dt><dd data-testid="profile-id">{{ auth.user.platform_user_id }}</dd></div>
          <div><dt>账号角色</dt><dd data-testid="profile-role">{{ isAdmin ? '管理员' : '普通用户' }}</dd></div>
        </dl>
        <p class="privacy-note">本页仅展示账号基本信息，不展示密码、密码哈希、会话 Cookie 或任何内部认证信息。</p>
      </section>

      <section class="p-card">
        <h2>阅读设置与入口</h2>
        <div class="links">
          <router-link to="/my-books?tab=interests" class="link-item">
            <b>我的兴趣</b><span>查看当前兴趣画像与偏好摘要</span>
          </router-link>
          <router-link to="/onboarding" class="link-item">
            <b>兴趣引导</b><span>首次兴趣引导（初始偏好持久化待阶段 D 接入）</span>
          </router-link>
          <router-link to="/my-books" class="link-item">
            <b>我的书架</b><span>我的评分、收藏、最近浏览与预测记录</span>
          </router-link>
          <router-link v-if="isAdmin" to="/admin/overview" class="link-item" data-testid="profile-admin-entry">
            <b>管理端</b><span>进入管理员后台（管理员权限）</span>
          </router-link>
        </div>
      </section>

      <div class="actions">
        <button type="button" class="btn-logout" data-testid="profile-logout" @click="doLogout">退出登录</button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.profile-page { display: flex; flex-direction: column; gap: 18px; max-width: 820px; }
.head .eyebrow { font-size: 12px; letter-spacing: .14em; color: var(--u-accent, #9a4a31); font-weight: 600; }
.head h1 { margin: 6px 0 0; font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif; font-size: clamp(26px, 3.6vw, 34px); }
.head .sub { margin: 8px 0 0; color: var(--u-muted, #7d7365); font-size: 13px; }
.p-card {
  background: var(--u-paper, #fffdf8); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 16px; padding: 22px; display: flex; flex-direction: column; gap: 14px;
  box-shadow: var(--u-shadow, 0 10px 30px rgba(60, 44, 28, .07));
}
.p-card h2 { margin: 0; font-size: 16px; font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif; }
.info { margin: 0; display: grid; grid-template-columns: 1fr 1fr; gap: 12px 20px; }
.info div { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.info dt { font-size: 12px; color: var(--u-muted, #7d7365); }
.info dd { margin: 0; font-size: 14px; color: var(--u-ink, #241f1a); font-weight: 600; word-break: break-all; }
.privacy-note { margin: 0; font-size: 12px; color: var(--u-muted, #7d7365); border-top: 1px dashed var(--u-line-soft, #eee6d8); padding-top: 10px; }
.links { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
.link-item {
  display: flex; flex-direction: column; gap: 2px; padding: 12px 14px; border-radius: 12px;
  border: 1px solid var(--u-line-soft, #eee6d8); background: var(--u-paper-2, #fbf6ec);
  text-decoration: none; color: inherit; transition: border-color .15s;
}
.link-item:hover { border-color: #cfbca4; }
.link-item b { font-size: 14px; color: var(--u-ink, #241f1a); }
.link-item span { font-size: 12px; color: var(--u-muted, #7d7365); }
.actions { display: flex; justify-content: flex-start; }
.btn-logout {
  padding: 8px 20px; border-radius: 999px; border: 1px solid var(--u-line, #e3d9c8);
  background: transparent; color: var(--u-muted, #7d7365); font: inherit; font-size: 13px; cursor: pointer;
}
.btn-logout:hover { color: #8f2f1e; border-color: #e2bbb0; background: #fbf1ed; }
@media (max-width: 560px) {
  .info, .links { grid-template-columns: 1fr; }
}
</style>
