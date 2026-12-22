<script setup>
import { ref, onMounted } from 'vue';

const users = ref([]), uid = ref(null);
const profile = ref(null), history = ref([]);
const status = ref('');

async function loadUsers() {
  try { users.value = await fetch('/api/users?limit=50&min_ratings=50').then(r => r.json()); }
  catch (e) { status.value = `用户列表加载失败：${e.message}`; }
}

async function load() {
  if (!uid.value) return;
  status.value = '';
  try {
    const data = await fetch(`/api/users/${uid.value}`).then(r => r.json());
    profile.value = data.profile;
    history.value = data.recent_ratings;
  } catch (e) { status.value = `画像加载失败：${e.message}`; }
}

onMounted(loadUsers);
</script>

<template>
  <div class="note">用户画像由评分数据聚合生成（t_user_profile）；兴趣引导 = 新用户先勾选兴趣获得内容匹配推荐，评分满 5 条后自动并入协同过滤。</div>
  <div class="card">
    <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
      <label>选择用户：</label>
      <select v-model.number="uid" style="flex:1;min-width:180px">
        <option v-for="u in users" :key="u.user_id" :value="u.user_id">
          用户 {{ u.user_id }}（评 {{ u.n_ratings }} 本）
        </option>
      </select>
      <button class="act" :disabled="!uid" @click="load">查看画像</button>
    </div>
  </div>

  <template v-if="profile">
    <div class="grid g4">
      <div class="stat"><b>{{ profile.user_id }}</b><span>用户 ID</span></div>
      <div class="stat"><b>{{ profile.n_ratings }}</b><span>累计评分（本）</span></div>
      <div class="stat"><b>{{ profile.avg_rating }}</b><span>个人平均分（1~10）</span></div>
      <div class="stat"><b style="font-size:15px">{{ profile.location || '未知' }}</b><span>所在地区</span></div>
    </div>

    <div class="card" style="margin-top:18px">
      <h2>评分历史（按评分降序，前 50 条）</h2>
      <p class="sub">这就是协同过滤学习该用户偏好的原始依据</p>
      <table>
        <thead><tr><th>ISBN</th><th>书名</th><th>作者</th><th class="num">评分</th></tr></thead>
        <tbody>
          <tr v-for="h in history" :key="h.isbn">
            <td>{{ h.isbn }}</td>
            <td>{{ h.title?.slice(0, 60) || '（书目已缺失）' }}</td>
            <td>{{ h.author?.slice(0, 28) }}</td>
            <td class="num">{{ h.rating }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </template>
  <p v-if="status" class="err" style="margin-top:8px">{{ status }}</p>
</template>
