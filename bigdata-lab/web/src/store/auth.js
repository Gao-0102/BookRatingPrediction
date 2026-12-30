// P4-6 认证状态与行为事件助手（模块级单例 store，Vue 组件共享）
// - 用户身份仅来自后端会话（HttpOnly Cookie），前端不保存/伪造任何用户 ID；
// - 行为事件统一经 postEvent 提交：每次逻辑行为生成唯一 event_id（UUID），
//   后端按 event_id 幂等，重复/重试不会重复累计兴趣。
import { reactive } from 'vue';

export const auth = reactive({
  user: null,          // {platform_user_id, username, display_name} | null
  loaded: false,
  lastTaskId: null,    // 最近一次行为触发的推荐任务 request_id（供推荐页轮询状态）
});

export async function refreshAuth() {
  try {
    const r = await fetch('/api/auth/me');
    const data = await r.json();
    auth.user = data.authenticated ? data : null;
  } catch { auth.user = null; }
  auth.loaded = true;
}

export async function logout() {
  try { await fetch('/api/auth/logout', { method: 'POST' }); } catch {}
  auth.user = null;
}

// 已提交事件的 event_id 登记（防止网络重试时换 ID 造成重复业务行为）
const sentEventIds = new Set();

export function newEventId(prefix = 'ev') {
  let id;
  do {
    id = `${prefix}_${crypto.randomUUID().replace(/-/g, '').slice(0, 20)}`;
  } while (sentEventIds.has(id));
  sentEventIds.add(id);
  return id;
}

/**
 * 提交行为事件（仅登录用户）。身份由后端从会话解析，前端不传 user_id。
 * 返回后端响应（accepted/duplicate/task_request_id 等）；失败返回 null。
 * 网络失败自动重试 1 次（同一 event_id，后端幂等保证不重复累计）。
 */
export async function postEvent(eventType, { bookId = null, rating = null, query = null } = {}) {
  if (!auth.user) return null;
  const body = {
    event_id: newEventId(eventType.slice(0, 6)),
    user_id_type: 'platform_user_id',
    event_type: eventType,
    source: 'web',
    payload: {},
  };
  if (bookId) { body.book_id = String(bookId); body.book_id_type = 'bx_book_id'; }
  if (rating !== null && rating !== undefined) body.payload.rating = rating;
  if (query) body.payload.query = query;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const r = await fetch('/api/events', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (r.status === 401 || r.status === 403) { auth.user = null; return null; }
      const data = await r.json();
      if (data?.task_request_id) auth.lastTaskId = data.task_request_id;
      return data;
    } catch {
      if (attempt === 1) return null; // 重试用同一 event_id，不会重复累计
    }
  }
}
