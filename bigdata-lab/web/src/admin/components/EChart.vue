<!-- P4-Admin-3 通用 ECharts 容器：option 变化即 setOption，容器尺寸变化自动 resize -->
<script setup>
import { ref, watch, onMounted, onBeforeUnmount, shallowRef } from 'vue';
import * as echarts from 'echarts';

const props = defineProps({
  option: { type: Object, required: true },
  height: { type: String, default: '320px' },
});

const el = ref(null);
const chart = shallowRef(null);
let ro = null;

function render() {
  if (!chart.value) return;
  chart.value.setOption(props.option, true);
  // 调试/校验辅助：把当前 option 序列化到 data 属性（函数项自动省略），便于核对图表数值与 API 一致
  try { el.value.setAttribute('data-ec-option', JSON.stringify(props.option)); } catch { /* 忽略 */ }
}

onMounted(() => {
  chart.value = echarts.init(el.value);
  render();
  if (typeof ResizeObserver !== 'undefined') {
    ro = new ResizeObserver(() => { if (chart.value) chart.value.resize(); });
    ro.observe(el.value);
  }
});

watch(() => props.option, render, { deep: true });

onBeforeUnmount(() => {
  if (ro) ro.disconnect();
  if (chart.value) { chart.value.dispose(); chart.value = null; }
});
</script>

<template>
  <div ref="el" class="echart" :style="{ height }" role="img"></div>
</template>

<style scoped>
.echart { width: 100%; }
</style>
