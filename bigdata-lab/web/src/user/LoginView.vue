<script setup>
import { ref, watch, computed, onMounted } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { auth, refreshAuth, logout } from '../store/auth.js';

const route = useRoute();
const router = useRouter();

const mode = computed(() => (route.meta.authMode === 'register' ? 'register' : 'login'));
const username = ref(''), password = ref(''), password2 = ref(''), displayName = ref('');
const busy = ref(false), err = ref('');
const switching = ref(false);

watch(mode, () => { err.value = ''; password.value = password2.value = ''; });
onMounted(refreshAuth);

function validate() {
  if (!/^[A-Za-z0-9_-]{3,32}$/.test(username.value))
    return '用户名须为 3–32 位字母/数字/下划线/连字符';
  if (password.value.length < 8) return '密码至少 8 位';
  if (mode.value === 'register' && password.value !== password2.value)
    return '两次输入的密码不一致';
  return '';
}

async function submit() {
  err.value = validate();
  if (err.value || busy.value) return;
  busy.value = true;
  try {
    const path = mode.value === 'login' ? '/api/auth/login' : '/api/auth/register';
    const body = { username: username.value, password: password.value };
    if (mode.value === 'register' && displayName.value) body.display_name = displayName.value;
    const r = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) { err.value = data?.detail || `请求失败（${r.status}）`; return; }
    await refreshAuth(); // 会话经 HttpOnly Cookie 建立，前端只读取身份摘要
    username.value = password.value = password2.value = displayName.value = '';
    // 管理员登录后直接进入管理端；普通用户进入用户首页（权限仍由后端 require_admin 实时校验）
    if (auth.user?.role === 'admin') await router.push('/admin/overview');
    else await router.push('/');
  } catch (e) { err.value = `网络错误：${e.message}`; }
  finally { busy.value = false; }
}

async function switchAccount() {
  if (switching.value) return;
  switching.value = true;
  await logout();
  switching.value = false;
  err.value = '';
}
</script>

<template>
  <div class="auth-shell">
    <div class="auth-top">
      <router-link to="/" class="back-link">← 返回首页</router-link>
      <router-link to="/" class="auth-brand" aria-label="BookWise 首页">
        <span class="mark">BW</span>
        <span><b>BookWise</b><small>开放图书评分预测与个性化推荐</small></span>
      </router-link>
      <span class="top-spacer"></span>
    </div>

    <main class="auth-main">
      <div class="auth-copy">
        <p class="eyebrow">WELCOME TO BOOKWISE</p>
        <h1>让每一次阅读选择<br />都有依据。</h1>
        <p class="lead">登录后，你的浏览、评分、收藏与搜索会进入平台的推荐闭环；所有身份均由服务端会话保证，行为数据按账号严格隔离。</p>
        <ul class="points">
          <li>真实书目检索：270,930 本 Book-Crossing 清洗书目</li>
          <li>行为驱动推荐：语义兴趣推荐与热门回退如实标注</li>
          <li>智能预测：书级口碑预测与个人评分预测区分呈现</li>
        </ul>
      </div>

      <section class="auth-card">
        <!-- 已登录状态 -->
        <template v-if="auth.user">
          <h2>当前已登录</h2>
          <p class="sub">当前账号：{{ auth.user.display_name || auth.user.username }}（{{ auth.user.role === 'admin' ? '管理员' : '普通用户' }}）</p>
          <div class="logged-actions">
            <router-link to="/" class="btn-primary">进入首页</router-link>
            <router-link v-if="auth.user.role === 'admin'" to="/admin/overview" class="btn-secondary">进入管理端</router-link>
            <button type="button" class="btn-text" :disabled="switching" @click="switchAccount">
              {{ switching ? '退出中…' : '退出并切换账号' }}
            </button>
          </div>
        </template>

        <!-- 登录 / 注册表单 -->
        <template v-else>
          <div class="auth-tabs" role="tablist" aria-label="登录或注册">
            <router-link to="/login" class="auth-tab" :class="{ on: mode === 'login' }"
                         role="tab" :aria-selected="mode === 'login'">登录</router-link>
            <router-link to="/register" class="auth-tab" :class="{ on: mode === 'register' }"
                         role="tab" :aria-selected="mode === 'register'">注册</router-link>
          </div>

          <h2>{{ mode === 'login' ? '登录平台账号' : '注册平台账号' }}</h2>
          <p class="sub">
            {{ mode === 'login'
              ? '登录后即可提交浏览 / 评分 / 收藏 / 搜索行为，并获得个性化动态推荐。'
              : '注册成功后自动登录（角色固定为普通用户）；管理员权限由系统受控运维分配。' }}
          </p>

          <form class="auth-form" @submit.prevent="submit">
            <label class="field">
              <span>用户名</span>
              <input v-model="username" autocomplete="username"
                     placeholder="用户名（3–32 位字母/数字/下划线/连字符）" />
            </label>
            <label class="field">
              <span>密码</span>
              <input v-model="password" type="password"
                     :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
                     placeholder="密码（至少 8 位）" />
            </label>
            <template v-if="mode === 'register'">
              <label class="field">
                <span>确认密码</span>
                <input v-model="password2" type="password" placeholder="确认密码" autocomplete="new-password" />
              </label>
              <label class="field">
                <span>昵称（可选）</span>
                <input v-model="displayName" placeholder="昵称（可选）" autocomplete="nickname" />
              </label>
            </template>
            <p v-if="err" class="err" role="alert">{{ err }}</p>
            <button class="btn-primary submit" type="submit" :disabled="busy">
              {{ busy ? '提交中…' : (mode === 'login' ? '登录' : '注册并登录') }}
            </button>
          </form>

          <p class="switch-line">
            {{ mode === 'login' ? '还没有账号？' : '已有账号？' }}
            <router-link :to="mode === 'login' ? '/register' : '/login'" class="switch-link">
              {{ mode === 'login' ? '去注册' : '去登录' }}
            </router-link>
          </p>
        </template>
      </section>
    </main>
  </div>
</template>

<style scoped>
.auth-shell {
  --u-bg: #f5efe4;
  --u-paper: #fffdf8;
  --u-ink: #241f1a;
  --u-ink-2: #4b443a;
  --u-muted: #7d7365;
  --u-line: #e3d9c8;
  --u-line-soft: #eee6d8;
  --u-accent: #9a4a31;
  --u-accent-dark: #7a3521;
  --u-accent-soft: #f3e4da;
  min-height: 100vh; box-sizing: border-box; padding: 20px clamp(16px, 4vw, 48px) 48px;
  background:
    radial-gradient(900px 380px at 85% -5%, rgba(154, 74, 49, .10), transparent 62%),
    radial-gradient(700px 340px at 5% 100%, rgba(79, 111, 94, .08), transparent 60%),
    var(--u-bg);
  color: var(--u-ink);
  font-family: -apple-system, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
  line-height: 1.65;
  display: flex; flex-direction: column;
}
.auth-top { display: flex; align-items: center; justify-content: space-between; max-width: 1080px; width: 100%; margin: 0 auto 10px; }
.back-link { color: var(--u-muted); text-decoration: none; font-size: 13px; }
.back-link:hover { color: var(--u-accent); }
.auth-brand { display: flex; align-items: center; gap: 8px; text-decoration: none; color: var(--u-ink); }
.auth-brand .mark {
  width: 32px; height: 32px; border-radius: 9px; display: inline-flex; align-items: center; justify-content: center;
  background: linear-gradient(145deg, var(--u-accent), var(--u-accent-dark)); color: #fff8ee;
  font-family: Georgia, serif; font-weight: 700; font-size: 13px;
}
.auth-brand span:last-child { display: flex; flex-direction: column; line-height: 1.2; }
.auth-brand b { font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif; font-size: 17px; }
.auth-brand small { font-size: 10px; color: var(--u-muted); }
.top-spacer { width: 80px; }
.auth-main {
  flex: 1; display: grid; grid-template-columns: minmax(0, 1.05fr) minmax(320px, 420px);
  gap: clamp(24px, 5vw, 64px); align-items: center;
  max-width: 1080px; width: 100%; margin: 0 auto; padding: 24px 0 40px;
}
.eyebrow { margin: 0 0 10px; font-size: 12px; letter-spacing: .16em; color: var(--u-accent); font-weight: 600; }
.auth-copy h1 {
  margin: 0; font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif;
  font-size: clamp(30px, 4.6vw, 46px); line-height: 1.22; color: var(--u-ink);
}
.lead { margin: 16px 0 0; color: var(--u-ink-2); font-size: 14px; max-width: 460px; }
.points { margin: 22px 0 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }
.points li { position: relative; padding-left: 18px; font-size: 13px; color: var(--u-ink-2); }
.points li::before { content: ''; position: absolute; left: 0; top: 8px; width: 6px; height: 6px; border-radius: 50%; background: var(--u-accent); opacity: .65; }
.auth-card {
  background: var(--u-paper); border: 1px solid var(--u-line); border-radius: 18px;
  padding: 26px 26px 22px; box-shadow: 0 18px 46px rgba(60, 44, 28, .10);
}
.auth-card h2 { margin: 14px 0 4px; font-size: 20px; font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif; }
.sub { margin: 0 0 14px; color: var(--u-muted); font-size: 12.5px; }
.auth-tabs { display: inline-flex; gap: 4px; padding: 3px; border-radius: 999px; background: #f3ebde; border: 1px solid var(--u-line-soft); }
.auth-tab { padding: 5px 18px; border-radius: 999px; font-size: 13px; color: var(--u-ink-2); text-decoration: none; }
.auth-tab.on { background: var(--u-paper); color: var(--u-accent-dark); font-weight: 600; box-shadow: 0 1px 4px rgba(60, 44, 28, .10); }
.auth-form { display: flex; flex-direction: column; gap: 12px; margin-top: 6px; }
.field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--u-ink-2); }
.field input {
  width: 100%; padding: 10px 12px; border: 1px solid var(--u-line); border-radius: 10px;
  background: #fffdf8; font: inherit; font-size: 14px; color: var(--u-ink); outline: none;
  transition: border-color .15s, box-shadow .15s;
}
.field input:focus { border-color: #c8a58e; box-shadow: 0 0 0 3px rgba(154, 74, 49, .10); }
.field input::placeholder { color: #a39887; font-size: 13px; }
.err {
  margin: 0; padding: 8px 12px; border-radius: 9px; background: #fbf1ed;
  border: 1px solid #ecd0c8; color: #8f2f1e; font-size: 12.5px;
}
.btn-primary, .btn-secondary {
  display: inline-flex; align-items: center; justify-content: center;
  padding: 10px 18px; border-radius: 999px; font-size: 14px; text-decoration: none;
  cursor: pointer; font-family: inherit; border: 1px solid transparent; transition: all .15s;
}
.btn-primary { background: var(--u-accent); color: #fff9f0; }
.btn-primary:hover { background: var(--u-accent-dark); }
.btn-primary:disabled { opacity: .65; cursor: wait; }
.btn-secondary { background: #fffdf8; color: var(--u-accent-dark); border-color: #d9bfae; }
.btn-secondary:hover { background: #fbf2e8; }
.submit { width: 100%; margin-top: 2px; }
.switch-line { margin: 14px 0 0; font-size: 12.5px; color: var(--u-muted); }
.switch-link { color: var(--u-accent); text-decoration: none; }
.switch-link:hover { text-decoration: underline; }
.logged-actions { display: flex; flex-direction: column; gap: 10px; margin-top: 8px; }
.btn-text { background: none; border: 0; padding: 4px; color: var(--u-muted); font: inherit; font-size: 13px; cursor: pointer; text-align: center; }
.btn-text:hover { color: var(--u-accent-dark); }
@media (max-width: 860px) {
  .auth-main { grid-template-columns: 1fr; align-items: start; padding-top: 12px; }
  .auth-copy h1 br { display: none; }
  .points { display: none; }
  .top-spacer { display: none; }
}
</style>
