<script setup>
import { ref, onMounted } from 'vue';

const meta = ref(null), status = ref('正在加载…');
onMounted(async () => {
  try { meta.value = await fetch('/api/meta/system').then(r => r.json()); status.value = ''; }
  catch (e) { status.value = `加载失败：${e.message}`; }
});
</script>

<template>
  <p v-if="status" class="status">{{ status }}</p>
  <template v-if="meta">
    <div class="card">
      <h2>{{ meta.project }}</h2>
      <p class="sub">{{ meta.pipeline }}</p>
      <p style="margin:0"><b>服务架构：</b>{{ meta.serving_architecture }}</p>
    </div>

    <div class="card">
      <h2>三路数据来源</h2>
      <table>
        <thead><tr><th style="width:70px">路</th><th>名称</th><th>规模与口径</th></tr></thead>
        <tbody>
          <tr v-for="s in meta.data_sources" :key="s.route">
            <td>{{ s.route }}</td><td>{{ s.name }}</td><td>{{ s.detail }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="card">
      <h2>技术栈</h2>
      <p style="margin:0">
        <span v-for="t in meta.stack" :key="t" class="badge" style="margin:3px 6px 3px 0">{{ t }}</span>
      </p>
    </div>

    <div class="card">
      <h2>口径与免责说明</h2>
      <p style="margin:0">{{ meta.replay_label }}</p>
    </div>
  </template>
</template>
