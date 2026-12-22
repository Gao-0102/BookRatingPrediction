<script setup>
import { ref, onMounted } from 'vue';

const data = ref(null), status = ref('正在加载…');

onMounted(async () => {
  try { data.value = await fetch('/api/predict/baseline?limit=20').then(r => r.json()); status.value = ''; }
  catch (e) { status.value = `加载失败：${e.message}`; }
});
</script>

<template>
  <div class="note">{{ data?.note || '基线规则排序；深度模型导出接入后，本页将切换为模型预测分' }}</div>
  <p v-if="status" class="status">{{ status }}</p>

  <div v-if="data" class="card">
    <h2>A · 高口碑书目预测排序（历史书目 · 评分人数 ≥50）</h2>
    <p class="sub">基线口径：BX 均分降序——"这本书会被打几分"的排序出口演示</p>
    <table>
      <thead><tr><th class="num">#</th><th>书名</th><th>作者</th><th class="num">评分人数</th><th class="num">预测分（基线）</th></tr></thead>
      <tbody>
        <tr v-for="b in data.high_score" :key="b.isbn">
          <td class="num">{{ b.rank_no }}</td>
          <td>{{ b.title?.slice(0, 60) }}</td>
          <td>{{ b.author?.slice(0, 28) }}</td>
          <td class="num">{{ b.cnt }}</td>
          <td class="num">{{ Number(b.baseline_score).toFixed(2) }}</td>
        </tr>
      </tbody>
    </table>
  </div>

  <div v-if="data" class="card">
    <h2>B · 冷启动候选（OL 已采集 · BX 评分稀疏 ≤3）</h2>
    <p class="sub">无协同信号的新书目——协同过滤无法覆盖，内容模型接入后可预测；当前按 OL 平台评分人数排序</p>
    <table>
      <thead><tr><th class="num">#</th><th>书名</th><th>作者</th><th class="num">出版年</th><th class="num">OL 评分人数</th><th class="num">OL 均分</th></tr></thead>
      <tbody>
        <tr v-for="b in data.cold_start" :key="b.isbn">
          <td class="num">{{ b.rank_no }}</td>
          <td>{{ b.title?.slice(0, 60) }}</td>
          <td>{{ b.author?.slice(0, 28) }}</td>
          <td class="num">{{ b.pub_year ?? '—' }}</td>
          <td class="num">{{ b.ol_cnt ?? '—' }}</td>
          <td class="num">{{ b.ol_avg != null ? Number(b.ol_avg).toFixed(2) : '—' }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
