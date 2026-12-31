// P4-Admin-3 管理员端数据加载组合式函数
// 真实 API 调用：loading / error / data 三态显式管理，不填任何模拟数据。
import { ref, onMounted } from 'vue';
import { adminGet } from './api.js';
import { refreshAuth } from '../store/auth.js';

/**
 * @param {string} path    /api/admin 后的路径，如 '/overview'
 * @param {function|null} params  每次请求时求值的参数函数（可读取筛选 ref）
 */
export function useAdminResource(path, params = null, { immediate = true } = {}) {
  const data = ref(null);
  const loading = ref(false);
  const error = ref(null);
  let seq = 0; // 防止竞态：只采纳最后一次请求

  async function load(overrideParams = undefined) {
    const mySeq = ++seq;
    loading.value = true;
    error.value = null;
    try {
      let p;
      if (overrideParams !== undefined) p = overrideParams;
      else if (typeof params === 'function') p = params();
      else p = params;
      const res = await adminGet(path, p);
      if (mySeq === seq) data.value = res;
    } catch (e) {
      if (mySeq === seq) {
        error.value = e;
        data.value = null;
        // 401/403：刷新会话与角色 → 由 AdminLayout 展示现有「登录引导 / 403 无权限」状态
        // （不在每个图表组件里重复实现权限判断逻辑）
        if (e && (e.status === 401 || e.status === 403)) {
          try { await refreshAuth(); } catch { /* 忽略 */ }
        }
      }
    } finally {
      if (mySeq === seq) loading.value = false;
    }
  }

  if (immediate) onMounted(() => { load(); });
  return { data, loading, error, load };
}
