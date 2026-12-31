// P4-Admin-3 管理员端 API 客户端（只读 GET /api/admin/*）
// 权限边界在后端 require_admin（每请求实时查库）；前端仅做体验层错误提示。

export class AdminApiError extends Error {
  constructor(status, detail) {
    super(detail || `请求失败（HTTP ${status}）`);
    this.status = status;
    this.detail = detail || '';
  }
}

export async function adminGet(path, params) {
  let qs = '';
  if (params) {
    const sp = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== null && v !== undefined && v !== '') sp.set(k, String(v));
    });
    const s = sp.toString();
    if (s) qs = '?' + s;
  }
  let r;
  try {
    r = await fetch(`/api/admin${path}${qs}`, { headers: { Accept: 'application/json' } });
  } catch (e) {
    throw new AdminApiError(0, '网络不可达或服务未启动');
  }
  let body = null;
  try { body = await r.json(); } catch { /* 非 JSON 响应 */ }
  if (!r.ok) {
    const detail = body && body.detail ? String(body.detail) : '';
    throw new AdminApiError(r.status, detail);
  }
  return body;
}

// 管理员端错误文案映射（真实语义，不掩盖错误）
export function describeAdminError(e) {
  if (!e) return '未知错误';
  const st = e.status;
  if (st === 401) return '401 未登录：登录状态已失效，请前往普通用户端重新登录管理员账号';
  if (st === 403) return '403 无权限：当前账号无管理员权限（或管理员权限已被收回）';
  if (st === 404) return `暂不具备数据条件：${e.detail || '数据资产缺失'}`;
  if (st === 422) return `数据格式不符合预期：${e.detail || '字段缺失'}`;
  if (st === 502) return `评估资产读取失败：${e.detail || '格式错误'}`;
  return `加载失败（HTTP ${st}）：${e.detail || e.message || '未知错误'}`;
}
