<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue';
import { auth, postEvent } from '../store/auth.js';

// ---------- 既有功能：BX 历史用户离线推荐演示（保留，不破坏） ----------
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

// ---------- P4-6：我的动态推荐（登录用户，platform_user_id 身份来自会话） ----------
const myItems = ref([]), myBatch = ref(null);
const myBusy = ref(false), myStatus = ref('');
// 推荐来源区分（不把热门回退伪装成个性化语义推荐）
const REASON_LABEL = {
  semantic_interest: '语义兴趣推荐',
  popular_fallback: '热门回退',
};
const timer = ref(null);

async function loadMyRecs() {
  if (!auth.user) { myItems.value = []; myBatch.value = null; return; }
  myBusy.value = true; myStatus.value = '';
  try {
    const r = await fetch('/api/me/recommendations?top_k=20');
    if (r.status === 404) {
      myItems.value = []; myBatch.value = null;
      myStatus.value = '暂无推荐批次：产生浏览/评分/收藏/搜索行为后，Worker 会自动生成';
      return;
    }
    if (!r.ok) { myStatus.value = `推荐加载失败（${r.status}）`; return; }
    const data = await r.json();
    myItems.value = data.items; myBatch.value = data;
  } catch (e) { myStatus.value = `推荐加载失败：${e.message}`; }
  finally { myBusy.value = false; }
}

// 行为触发的推荐任务状态轮询（pending/processing/merged/success/failed 如实展示）
const taskInfo = ref(null);
async function pollTask() {
  if (!auth.lastTaskId) { taskInfo.value = null; return; }
  try {
    const r = await fetch(`/api/recommendation-tasks/${auth.lastTaskId}`);
    if (r.ok) {
      taskInfo.value = await r.json();
      if (['success', 'failed'].includes(taskInfo.value.task_status)
          || taskInfo.value.task_status === 'merged' && taskInfo.value.final_batch_id) {
        await loadMyRecs();
      }
    }
  } catch {}
}

async function clickRec(it) {
  const resp = await postEvent('click_recommendation', { bookId: it.bx_book_id });
  myStatus.value = resp?.accepted
    ? `已记录点击（第 ${it.rank} 名推荐）· 推荐将在后台更新`
    : '点击记录失败';
}

function startPolling() {
  timer.value = setInterval(pollTask, 4000);
}

onMounted(() => { loadUsers(); loadMyRecs(); startPolling(); });
onBeforeUnmount(() => clearInterval(timer.value));
</script>

<template>
  <div class="note">
    推荐结果由离线导出脚本写入结果表（method 标注来源），API 只查表不在线跑模型——换模型只需重跑导出脚本，本页零改动。
    当前 method=<span class="badge">{{ method || '—' }}</span>
  </div>

  <!-- P4-6：我的动态推荐（登录用户） -->
  <div class="card" v-if="auth.user">
    <h2>我的动态推荐（行为驱动 · 实时生成）</h2>
    <p class="sub">
      由浏览 / 评分 / 收藏 / 搜索行为触发，Worker 用语义向量异步生成。
      推荐来源如实标注：<span class="badge">语义兴趣推荐</span> 为个性化结果，
      <span class="badge warn">热门回退</span> 为候选不足时的兜底（非个性化）。
      <button class="act" style="padding:4px 14px;margin-left:10px" :disabled="myBusy" @click="loadMyRecs">刷新</button>
    </p>
    <p v-if="taskInfo" class="status" style="margin:6px 0">
      最近推荐任务 {{ taskInfo.request_id }}：
      <span class="badge" :class="{warn: ['pending','processing','merged'].includes(taskInfo.task_status)}">
        {{ taskInfo.task_status }}</span>
      <template v-if="taskInfo.task_status === 'merged'">
        → 已合并至最终任务 {{ taskInfo.final_request_id }}
        <span class="badge" :class="{warn: taskInfo.final_task_status !== 'success'}">{{ taskInfo.final_task_status }}</span>
      </template>
      <template v-if="taskInfo.task_status === 'pending' || taskInfo.task_status === 'processing'">
        · Worker 处理中，完成后自动刷新…
      </template>
      <template v-if="taskInfo.task_status === 'failed'"> · 生成失败，请稍后重试行为</template>
    </p>
    <div v-if="myBatch" class="sub" style="margin-bottom:10px">
      批次 {{ myBatch.batch_id?.slice(0, 8) }}… · 模型 {{ myBatch.model_id }} v{{ myBatch.model_version }}
      · 共 {{ myItems.length }} 条
    </div>
    <div v-for="it in myItems" :key="it.rank" class="rec-item">
      <div class="rank">{{ it.rank }}</div>
      <div style="flex:1">
        <h3>{{ it.title || it.isbn || it.bx_book_id }}</h3>
        <p class="meta">{{ it.author || '佚名' }}
          <span v-if="it.score !== null && it.score !== undefined"> · 相似度 {{ Number(it.score).toFixed(4) }}</span>
        </p>
        <p class="reason">
          <span class="badge" :class="{warn: it.reason_code === 'popular_fallback'}">
            {{ REASON_LABEL[it.reason_code] || it.reason_code }}</span>
          {{ it.reason_text }}
        </p>
      </div>
      <button class="act" style="padding:4px 12px;align-self:center" @click="clickRec(it)">感兴趣</button>
    </div>
    <p v-if="myStatus" class="status">{{ myStatus }}</p>
  </div>
  <div class="card" v-else>
    <h2>我的动态推荐</h2>
    <p class="sub">登录后此处展示由你的真实行为驱动的个性化动态推荐。</p>
  </div>

  <!-- 既有功能保留：BX 历史用户离线推荐演示 -->
  <div class="card">
    <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
      <label>BX 历史用户演示（评分 ≥50 的活跃用户，离线协同过滤批次）：</label>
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
    <h2>BX 用户 Top-10 推荐（离线批次）</h2>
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
