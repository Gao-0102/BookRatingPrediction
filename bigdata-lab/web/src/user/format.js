// 用户端共享格式化与文案映射（仅展示层，不生成任何业务数据）

export function fmtAvg(v) {
  if (v === null || v === undefined || v === '' || Number.isNaN(Number(v))) return '—';
  const n = Number(v);
  return n > 0 ? n.toFixed(2) : '—';
}

export function fmtCount(v) {
  const n = Number(v || 0);
  return Number.isFinite(n) ? n.toLocaleString('en-US') : '0';
}

// 行为兴趣计数器中文名（仅翻译既有 key，不臆造数值）
export const EVENT_LABEL = {
  view: '浏览',
  favorite: '收藏',
  unfavorite: '取消收藏',
  rating: '评分',
  search: '搜索',
  click_recommendation: '推荐点击',
};

export const REASON_LABEL = {
  semantic_interest: '语义兴趣推荐',
  popular_fallback: '热门回退',
};

export function reasonLabel(code) {
  return REASON_LABEL[code] || code || '推荐';
}
