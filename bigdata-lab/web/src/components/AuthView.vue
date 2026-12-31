<script setup>
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { auth, refreshAuth } from '../store/auth.js';

const router = useRouter();
const mode = ref('login'); // login | register
const username = ref(''), password = ref(''), password2 = ref(''), displayName = ref('');
const busy = ref(false), err = ref('');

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
    const data = await r.json();
    if (!r.ok) { err.value = data?.detail || `请求失败（${r.status}）`; return; }
    await refreshAuth(); // 会话经 HttpOnly Cookie 建立，前端只读取身份摘要
    username.value = password.value = password2.value = displayName.value = '';
    // 管理员登录后直接进入管理端（权限仍由后端 require_admin 实时校验）
    if (auth.user?.role === 'admin') {
      await router.push('/admin/overview');
    }
  } catch (e) { err.value = `网络错误：${e.message}`; }
  finally { busy.value = false; }
}
</script>

<template>
  <div class="card" style="max-width:520px;margin:0 auto">
    <h2>{{ mode === 'login' ? '登录' : '注册' }}平台账号</h2>
    <p class="sub">
      登录后才能提交行为（浏览/评分/收藏/搜索）并获得个性化动态推荐；
      身份由服务端会话（HttpOnly Cookie）保证，行为数据按账号严格隔离。
    </p>
    <form @submit.prevent="submit" style="display:grid;gap:10px">
      <input v-model="username" placeholder="用户名（3–32 位字母/数字/下划线/连字符）" autocomplete="username" />
      <input v-model="password" type="password" placeholder="密码（至少 8 位）"
             :autocomplete="mode === 'login' ? 'current-password' : 'new-password'" />
      <input v-if="mode === 'register'" v-model="password2" type="password"
             placeholder="确认密码" autocomplete="new-password" />
      <input v-if="mode === 'register'" v-model="displayName" placeholder="昵称（可选）" />
      <button class="act" type="submit" :disabled="busy">
        {{ busy ? '提交中…' : (mode === 'login' ? '登录' : '注册并登录') }}
      </button>
    </form>
    <p v-if="err" class="err">{{ err }}</p>
    <p class="status" style="margin-top:12px">
      {{ mode === 'login' ? '还没有账号？' : '已有账号？' }}
      <a href="javascript:void(0)" style="color:var(--brand)"
         @click="mode = mode === 'login' ? 'register' : 'login'; err = ''">
        {{ mode === 'login' ? '去注册' : '去登录' }}
      </a>
    </p>
  </div>
</template>
