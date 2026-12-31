<script setup>
defineProps({
  title: { type: String, required: true },
  eyebrow: { type: String, default: '阶段 B · 框架页' },
  summary: { type: String, default: '' },
  apiHint: { type: String, default: '' },
  planned: { type: Array, default: () => [] },
  boundary: { type: String, default: '' },
});
</script>

<template>
  <div class="shell-page" data-testid="stage-shell">
    <nav class="crumbs" aria-label="面包屑">
      <router-link to="/">首页</router-link>
      <span aria-hidden="true">/</span>
      <span>{{ title }}</span>
    </nav>

    <header class="shell-head">
      <span class="eyebrow">{{ eyebrow }}</span>
      <h1>{{ title }}</h1>
      <p v-if="summary" class="summary">{{ summary }}</p>
    </header>

    <section class="shell-card">
      <slot />

      <div v-if="apiHint" class="row">
        <span class="k">真实接口</span>
        <code class="code">{{ apiHint }}</code>
      </div>

      <div v-if="planned.length" class="row">
        <span class="k">后续接入内容</span>
        <ul class="planned">
          <li v-for="(p, i) in planned" :key="i">{{ p }}</li>
        </ul>
      </div>

      <div v-if="boundary" class="boundary">
        <b>当前能力边界</b>
        <p>{{ boundary }}</p>
      </div>

      <div class="actions">
        <router-link to="/" class="btn-back">返回首页</router-link>
        <router-link to="/library" class="btn-link">浏览图书库 →</router-link>
      </div>
    </section>
  </div>
</template>

<style scoped>
.shell-page { display: flex; flex-direction: column; gap: 18px; max-width: 880px; }
.crumbs { display: flex; gap: 8px; align-items: center; font-size: 12.5px; color: var(--u-muted, #7d7365); }
.crumbs a { color: var(--u-muted, #7d7365); text-decoration: none; }
.crumbs a:hover { color: var(--u-accent, #9a4a31); }
.shell-head .eyebrow { font-size: 12px; letter-spacing: .14em; color: var(--u-accent, #9a4a31); font-weight: 600; }
.shell-head h1 {
  margin: 6px 0 0; font-family: Georgia, 'Noto Serif SC', 'Songti SC', serif;
  font-size: clamp(26px, 3.6vw, 36px); line-height: 1.25; color: var(--u-ink, #241f1a);
}
.summary { margin: 10px 0 0; color: var(--u-ink-2, #4b443a); font-size: 14px; max-width: 680px; }
.shell-card {
  background: var(--u-paper, #fffdf8); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 16px; padding: clamp(20px, 3vw, 28px); display: flex; flex-direction: column; gap: 16px;
  box-shadow: var(--u-shadow, 0 10px 30px rgba(60, 44, 28, .07));
}
.row { display: grid; grid-template-columns: 110px minmax(0, 1fr); gap: 12px; align-items: start; }
.k { font-size: 12px; color: var(--u-muted, #7d7365); padding-top: 2px; }
.code {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 12px;
  background: var(--u-paper-2, #fbf6ec); border: 1px solid var(--u-line-soft, #eee6d8);
  border-radius: 8px; padding: 6px 10px; color: var(--u-ink-2, #4b443a); word-break: break-all;
}
.planned { margin: 0; padding-left: 18px; font-size: 13px; color: var(--u-ink-2, #4b443a); line-height: 1.8; }
.boundary {
  background: #faf5e9; border: 1px solid #eadfc9; border-radius: 12px; padding: 12px 14px;
}
.boundary b { font-size: 12.5px; color: #8a5b1d; }
.boundary p { margin: 4px 0 0; font-size: 12.5px; color: var(--u-ink-2, #4b443a); line-height: 1.7; }
.actions { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; }
.btn-back {
  display: inline-flex; padding: 8px 18px; border-radius: 999px; text-decoration: none;
  background: var(--u-accent, #9a4a31); color: #fff9f0; font-size: 13px;
}
.btn-back:hover { background: var(--u-accent-dark, #7a3521); }
.btn-link { color: var(--u-accent, #9a4a31); text-decoration: none; font-size: 13px; }
.btn-link:hover { text-decoration: underline; }
@media (max-width: 560px) {
  .row { grid-template-columns: 1fr; gap: 4px; }
}
</style>
