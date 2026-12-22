<script setup>
import { ref, onMounted } from 'vue';

const users = ref([]), uid = ref(null);
const items = ref([]), method = ref('');
const busy = ref(false), status = ref('');

async function loadUsers() {
  try { users.value = await fetch('/api/users?limit=50&min_ratings=50').then(r => r.json()); }
  catch (e) { status.value = `用户列表加载失败：${e.message}`; }
}

async function recommend() {
  if (!uid.value) return;
  busy.value = true; status.value = '';
  try {
    const data = await fetch(`/api/recommend/${uid.value}?limit=10`).then(r => r.json());
    items.value = data.items;
    method.value = data.items[0]?.method || '';
    if (!data.items.length) status.value = '该用户暂无推荐结果';
  } catch (e) { status.value = `推荐加载失败：${e.message}`; }
  finally { busy.value = false; }
}

onMounted(loadUsers);
</script>

<template>
  <div class="note">
    推荐结果由离线导出脚本写入结果表（method 标注来源），API 只查表不在线跑模型——换模型只需重跑导出脚本，本页零改动。
    当前 method=<span class="badge">{{ method || '—' }}</span>
  </div>
  <div class="card">
    <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
      <label>选择用户（均为评分 ≥50 的活跃用户）：</label>
      <select v-model.number="uid" style="flex:1;min-width:180px">
        <option v-for="u in users" :key="u.user_id" :value="u.user_id">
          用户 {{ u.user_id }}（评 {{ u.n_ratings }} 本 · 均分 {{ u.avg_rating }}）
        </option>
      </select>
      <button class="act" :disabled="busy || !uid" @click="recommend">{{ busy ? '计算中…' : '获取推荐' }}</button>
    </div>
    <p class="sub" style="margin:10px 0 0">换一个用户 ID，推荐结果随之改变——依据是各自的评分历史（协同信号），结果可解释</p>
  </div>

  <div class="card" v-if="items.length">
    <h2>Top-10 推荐（已排除该用户已评分书目）</h2>
    <div v-for="it in items" :key="it.rank_no" class="rec-item">
      <div class="rank">{{ it.rank_no }}</div>
      <div style="flex:1">
        <h3>{{ it.title || it.isbn }}</h3>
        <p class="meta">{{ it.author || '佚名' }}{{ it.pub_year ? ' · ' + it.pub_year : '' }}
          <span v-if="it.bx_avg_rating"> · BX 均分 {{ Number(it.bx_avg_rating).toFixed(2) }}</span>
        </p>
        <p class="reason">{{ it.reason }}　<span class="badge">推荐分 {{ it.score }}</span></p>
      </div>
    </div>
  </div>
  <p v-if="status" class="err" style="margin-top:8px">{{ status }}</p>
</template>
