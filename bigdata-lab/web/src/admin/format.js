// P4-Admin-3 管理员端通用格式化助手（数字/百分比/时间）

export function fmtNum(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  return Number(v).toLocaleString('zh-CN');
}

// 比率（0~1）→ 百分比字符串，保留 digits 位；null → null（由调用方显示占位）
export function fmtPct(v, digits = 1) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return null;
  return (Number(v) * 100).toFixed(digits) + '%';
}

// 后端时间串：'YYYY-MM-DD HH:MM:SS[.ffffff]' 或 ISO 'YYYY-MM-DDTHH:MM:SS' → 前 19 位
export function fmtTime(s) {
  if (!s) return '—';
  const str = String(s).replace('T', ' ');
  const m = str.match(/^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})/);
  return m ? m[1] : str;
}

// 仅日期部分 'YYYY-MM-DD'
export function fmtDate(s) {
  if (!s) return '—';
  const m = String(s).match(/^(\d{4}-\d{2}-\d{2})/);
  return m ? m[1] : String(s);
}
