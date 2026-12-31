// P4-Admin-4（阶段 C）管理员后台 P1 图表 UI 测试（playwright-core + 本机 Chrome headless）
// 用法：node test_p4_admin_4_ui.cjs <admin_username> <password>
// 覆盖 5 张 P1 图表：C4/C5（数据分析）、C12（推荐模型）、C16/C17（系统运行）
// 验证：图表/卡片数值与真实 API 一致、粒度切换、空态、失败态、实例不重复、无控制台错误。
const { chromium } = require('playwright-core');
const fs = require('fs');

const BASE = 'http://127.0.0.1:18080';
const username = process.argv[2];
const password = process.argv[3];
if (!username || !password) { console.error('usage: node test_p4_admin_4_ui.cjs <username> <password>'); process.exit(2); }

const results = [];
const ok = (name, cond, detail = '') => {
  results.push({ name, pass: !!cond, detail });
  console.log(`[${cond ? 'PASS' : 'FAIL'}] ${name}` + (cond ? '' : ` — ${detail}`));
};
const fmt = (n) => Number(n).toLocaleString('zh-CN');
const approx = (a, b, eps = 1e-9) => Math.abs(Number(a) - Number(b)) <= eps;

async function apiGet(page, path) {
  return page.evaluate(async (p) => {
    const r = await fetch('/api/admin' + p);
    if (!r.ok) throw new Error('api ' + p + ' status ' + r.status);
    return r.json();
  }, path);
}
async function chartOpts(page) {
  return page.$$eval('.echart', (els) => els.map((e) => {
    const raw = e.getAttribute('data-ec-option');
    return raw ? JSON.parse(raw) : null;
  }));
}
async function waitCharts(page, n) {
  await page.waitForFunction((need) => document.querySelectorAll('.echart canvas').length >= need, n, { timeout: 20000 });
  await page.waitForFunction((need) => document.querySelectorAll('.echart[data-ec-option]').length >= need, n, { timeout: 20000 });
}
const text = (page, sel) => page.textContent(sel);

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  page.setDefaultTimeout(30000);
  const consoleErrors = [];
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', (e) => consoleErrors.push('pageerror: ' + e.message));

  // ---------- 登录 ----------
  await page.goto(`${BASE}/#/`);
  const stLogin = await page.evaluate(async ({ u, p }) => {
    const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: u, password: p }) });
    return r.status;
  }, { u: username, p: password });
  ok('login.admin_session', stLogin === 200, `status=${stLogin}`);

  // ============================================================ C4 + C5 数据分析
  await page.goto(`${BASE}/#/admin/data`);
  await waitCharts(page, 3);
  const pipe = await apiGet(page, '/data/pipeline');
  const dataText = await text(page, '.admin-page');
  const dataOpts = await chartOpts(page);
  const sp = pipe.sparsity_calibers;
  const lib = sp.caliber_library, ncf = sp.caliber_ncf_audit, gr = sp.caliber_lightgcn_graph;

  ok('C4.title_present', /C4 · .*交互稀疏度/.test(dataText), 'C4 title');
  ok('C4.three_calibers_cards', (await page.locator('.c4-card').count()) === 3, '3 caliber cards');
  ok('C4.library_values',
    dataText.includes(fmt(lib.users)) && dataText.includes(fmt(lib.books))
    && dataText.includes(fmt(lib.interactions)) && dataText.includes(Number(lib.density).toExponential(2))
    && dataText.includes('99.9995%'), `lib=${lib.density}/${lib.sparsity}`);
  ok('C4.ncf_values',
    dataText.includes(fmt(ncf.n_users)) && dataText.includes(fmt(ncf.n_books))
    && dataText.includes(fmt(ncf.linked_ratings)) && dataText.includes(Number(ncf.density).toExponential(2))
    && dataText.includes('99.9962%'), `ncf=${ncf.density}/${ncf.sparsity}`);
  ok('C4.graph_values',
    dataText.includes(fmt(gr.n_users_graph)) && dataText.includes(fmt(gr.n_items_graph))
    && dataText.includes(fmt(gr.n_edges)) && dataText.includes(Number(gr.density).toExponential(2)),
    `graph=${gr.density}`);
  ok('C4.no_merged_density_claim', /禁止合成单一密度/.test(dataText) && dataText.includes('不可互相替代或横比'), 'caliber discipline');

  const sc = pipe.semantic_coverage;
  const c5 = dataOpts[2];
  const c5Vals = c5.series[0].data.map((d) => d.value);
  const totalBooks = pipe.counts.bx_books_clean;
  ok('C5.title_present', /C5 · .*语义\/特征覆盖/.test(dataText), 'C5 title');
  ok('C5.ring_values_match_api',
    approx(c5Vals[0], sc.semantic_vectors) && approx(c5Vals[1], totalBooks - sc.semantic_vectors),
    `ui=${JSON.stringify(c5Vals)} api=${sc.semantic_vectors}/${totalBooks}`);
  ok('C5.ratio_and_featbooks',
    dataText.includes(fmt(sc.semantic_vectors)) && dataText.includes('13.3%')
    && dataText.includes(fmt(sc.feat_books)) && dataText.includes(fmt(sc.semantic_profile_users)),
    `ratio=${sc.ratio_vectors_over_all_books}`);
  ok('C5.gap3_honest', dataText.includes('GAP-3') && dataText.includes('不可算') && dataText.includes('不填 0'), 'GAP-3 note');

  // ============================================================ C12 推荐模型
  await page.goto(`${BASE}/#/admin/models`);
  await waitCharts(page, 7);
  const cov = await apiGet(page, '/rec/coverage');
  const mText = await text(page, '.admin-page');
  const mOpts = await chartOpts(page);
  const c12 = mOpts[6];
  const c12Vals = c12.series[0].data.map((d) => (typeof d === 'object' ? d.value : d));
  const gOrder = ['rec.semantic_dynamic', 'rec.popularity', 'rec.semantic_p2_top20'];
  ok('C12.title_present', /C12 · 推荐目录覆盖/.test(mText), 'C12 title');
  ok('C12.bar_values_match_api',
    c12Vals.length === gOrder.length && gOrder.every((k, i) => approx(c12Vals[i], cov.groups[k].distinct_books)),
    `ui=${JSON.stringify(c12Vals)} api=${gOrder.map((k) => cov.groups[k].distinct_books)}`);
  ok('C12.distinct_books_not_items',
    mText.includes(fmt(cov.groups['rec.semantic_dynamic'].distinct_books))
    && mText.includes(fmt(cov.groups['rec.popularity'].distinct_books))
    && mText.includes(fmt(cov.groups['rec.semantic_p2_top20'].distinct_books)), 'distinct_books shown');
  ok('C12.gap6_honest',
    mText.includes('GAP-6') && mText.includes('不填 0') && /热门集中度.*不展示|不展示、不臆造/.test(mText)
    && mText.includes(cov.computed_at.slice(0, 10)), 'GAP-6 + concentration limitation');
  ok('C12.no_group_merge',
    /不合并/.test(mText) && !/合计\s*32,953|32,953/.test(mText), 'no merged total');

  // ============================================================ C16 + C17 系统运行
  await page.goto(`${BASE}/#/admin/system`);
  await waitCharts(page, 3); // C14/C15/C16；C17 无失败任务时为空态不渲染图表
  const hr = await apiGet(page, '/system/worker-throughput?granularity=hour');
  const day = await apiGet(page, '/system/worker-throughput?granularity=day');
  const fail = await apiGet(page, '/system/task-failures');
  let sText = await text(page, '.admin-page');
  let sOpts = await chartOpts(page);
  const c16 = sOpts[2];
  const hrKeys = Object.keys(hr.throughput).sort();
  ok('C16.title_present', /C16 · Worker 处理量趋势/.test(sText), 'C16 title');
  ok('C16.x_axis_buckets_match_api',
    c16.xAxis.data.length === hrKeys.length, `ui=${c16.xAxis.data.length} api=${hrKeys.length}`);
  const seriesSum = Array.from({ length: hrKeys.length }, (_, i) => c16.series.reduce((a, s) => a + Number(s.data[i] || 0), 0));
  ok('C16.hour_stacked_total_match_api',
    hrKeys.every((k, i) => approx(seriesSum[i], hr.throughput[k])),
    `ui=${JSON.stringify(seriesSum)} api=${JSON.stringify(hrKeys.map((k) => hr.throughput[k]))}`);
  ok('C16.merged_counted_note',
    sText.includes('含 merged') && sText.includes('≠生成批次数') && sText.includes('不提供 Worker 存活判断'), 'C16 note');
  // 切换按日
  await page.locator('button.act.small', { hasText: '按日' }).click();
  const dayKeys = Object.keys(day.throughput).sort();
  await page.waitForFunction((need) => {
    const el = document.querySelectorAll('.echart[data-ec-option]')[2];
    if (!el) return false;
    try { return JSON.parse(el.getAttribute('data-ec-option')).xAxis.data.length === need; } catch { return false; }
  }, dayKeys.length, { timeout: 20000 });
  const sOpts2 = await chartOpts(page);
  const c16Day = sOpts2[2];
  const daySum = Array.from({ length: dayKeys.length }, (_, i) => c16Day.series.reduce((a, s) => a + Number(s.data[i] || 0), 0));
  ok('C16.switch_to_day_match_api',
    c16Day.xAxis.data.length === dayKeys.length && dayKeys.every((k, i) => approx(daySum[i], day.throughput[k])),
    `ui=${JSON.stringify(daySum)} api=${JSON.stringify(dayKeys.map((k) => day.throughput[k]))}`);
  ok('C16.day_bucket_label', c16Day.xAxis.data.every((x) => /^\d{2}-\d{2}$/.test(x)), JSON.stringify(c16Day.xAxis.data));

  ok('C17.title_present', /C17 · 任务失败原因分布/.test(sText), 'C17 title');
  let expectedSystemCharts = 3;
  if (fail.failed_total > 0) {
    expectedSystemCharts = 4;
    await waitCharts(page, 4);
    sOpts = await chartOpts(page);
    sText = await text(page, '.admin-page');
    const c17 = sOpts[3];
    const failTypes = Object.keys(fail.error_type_counts || {}).sort();
    const c17Map = Object.fromEntries(c17.yAxis.data.map((t, i) => [t, c17.series[0].data[i]]));
    ok('C17.bar_values_match_api',
      failTypes.length === c17.yAxis.data.length && failTypes.every((t) => c17Map[t] === fail.error_type_counts[t]),
      `ui=${JSON.stringify(c17Map)} api=${JSON.stringify(fail.error_type_counts)}`);
    const failRows = await page.locator('.chart-card').last().locator('tbody tr').count();
    ok('C17.detail_rows_match_api', failRows === fail.failed_total, `ui=${failRows} api=${fail.failed_total}`);
    const failAllowed = ['outbox_id', 'event_id', 'retry_count', 'error_type', 'error', 'failed_at', 'sent_at'];
    ok('C17.payload_sanitized',
      fail.items.every((i) => Object.keys(i).every((k) => failAllowed.includes(k)))
      && sText.includes('不返回 payload_json 原文') && sText.includes('脱敏'),
      'sanitized whitelist');
    ok('C17.test_injection_note', /验收测试注入/.test(sText) && /不代表线上真实故障率/.test(sText), 'test injection note');
  } else {
    ok('C17.live_empty_api', fail.empty === true && fail.failed_total === 0
      && Array.isArray(fail.items) && fail.items.length === 0 && fail.error_type_counts === null,
      JSON.stringify({ empty: fail.empty, failed_total: fail.failed_total, items: fail.items, counts: fail.error_type_counts }));
    ok('C17.live_empty_state_shown',
      await page.isVisible('text=无失败任务（空结果）') && (await page.locator('.echart').count()) === 3,
      `charts=${await page.locator('.echart').count()}`);
    // 用路由拦截的固定响应验证 C17 渲染路径（仅测试内 mock，不写库、不注入测试数据）
    const c17Page = await ctx.newPage();
    c17Page.setDefaultTimeout(30000);
    const fixture = {
      generated_at: '2026-12-31T00:00:00',
      time_range: { note: "status='failed' 全量（明细 limit 100）" },
      failed_total: 2,
      error_type_counts: { KeyError: 1, AttributeError: 1 },
      items: [
        { outbox_id: 900001, event_id: 'p45t_fail1', retry_count: 3, error_type: 'KeyError',
          error: "KeyError: 'payload missing user_id/user_id_type'", failed_at: '2026-12-31 01:01:50', sent_at: null },
        { outbox_id: 900002, event_id: 'p451t_m2broken', retry_count: 3, error_type: 'AttributeError',
          error: "AttributeError: 'str' object has no attribute 'items'", failed_at: '2026-12-31 01:02:35', sent_at: null },
      ],
      payload_note: '不返回 payload_json 原文（内含任务参数），仅返回脱敏白名单字段；error 服务端二次截断 ≤200 字符',
      empty: false,
    };
    await c17Page.route('**/api/admin/system/task-failures', (route) => route.fulfill({
      status: 200, contentType: 'application/json', body: JSON.stringify(fixture),
    }));
    await c17Page.goto(`${BASE}/#/admin/system`);
    await waitCharts(c17Page, 4);
    const fOpts = await chartOpts(c17Page);
    const fText = await text(c17Page, '.admin-page');
    const fC17 = fOpts[3];
    const fMap = Object.fromEntries(fC17.yAxis.data.map((t, i) => [t, fC17.series[0].data[i]]));
    ok('C17.fixture_bar_values',
      fMap.KeyError === 1 && fMap.AttributeError === 1 && fC17.yAxis.data.length === 2,
      JSON.stringify(fMap));
    const fRows = await c17Page.locator('.chart-card').last().locator('tbody tr').count();
    ok('C17.fixture_detail_rows', fRows === 2 && fText.includes('p45t_fail1') && fText.includes('p451t_m2broken'), `rows=${fRows}`);
    ok('C17.fixture_injection_note',
      /验收测试注入/.test(fText) && /不代表线上真实故障率/.test(fText)
      && fText.includes('不返回 payload_json 原文') && fText.includes('脱敏'), 'fixture note');
    await c17Page.close();
  }

  // ============================================================ 实例不重复 / 控制台
  for (let i = 0; i < 2; i++) {
    await page.goto(`${BASE}/#/admin/data`);
    await waitCharts(page, 3);
    await page.goto(`${BASE}/#/admin/system`);
    await waitCharts(page, expectedSystemCharts);
  }
  const instCount = await page.evaluate(() => document.querySelectorAll('div[_echarts_instance_]').length);
  ok('inst.no_duplicate_system', instCount === expectedSystemCharts, `instances=${instCount} expected=${expectedSystemCharts}`);
  await page.goto(`${BASE}/#/admin/data`);
  await waitCharts(page, 3);
  const instData = await page.evaluate(() => document.querySelectorAll('div[_echarts_instance_]').length);
  ok('inst.no_duplicate_data', instData === 3, `instances=${instData}`);
  ok('console.no_errors', consoleErrors.length === 0, consoleErrors.slice(0, 3).join(' || '));

  // ============================================================ 空态 / 失败态（路由拦截）
  const emptyPage = await ctx.newPage();
  emptyPage.setDefaultTimeout(30000);
  await emptyPage.route('**/api/admin/system/task-failures', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({
      generated_at: '2026-12-31T00:00:00', time_range: { note: "status='failed' 全量（明细 limit 100）" },
      failed_total: 0, error_type_counts: null, items: [], payload_note: '脱敏', empty: true,
    }),
  }));
  await emptyPage.route('**/api/admin/rec/coverage', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({
      generated_at: '2026-12-31T00:00:00', computed_at: '2026-12-31T00:00:00',
      time_range: { note: 't_rec_batch/t_rec_item 全量累计（含历史批次）' }, groups: {},
      bx_clean_users: 0, book_coverage_ratio: null, orphan_count: null, gap_note: 'GAP-6', empty: true,
    }),
  }));
  await emptyPage.goto(`${BASE}/#/admin/system`);
  await emptyPage.waitForSelector('text=无失败任务（空结果）', { timeout: 20000 });
  ok('state.c17_empty_shown', await emptyPage.isVisible('text=无失败任务（空结果）'), 'C17 empty');
  await emptyPage.goto(`${BASE}/#/admin/models`);
  await emptyPage.waitForSelector('text=暂无推荐批次覆盖数据（空结果）', { timeout: 20000 });
  ok('state.c12_empty_shown', await emptyPage.isVisible('text=暂无推荐批次覆盖数据（空结果）'), 'C12 empty');
  await emptyPage.close();

  const failPage = await ctx.newPage();
  failPage.setDefaultTimeout(30000);
  await failPage.route('**/api/admin/system/worker-throughput*', (route) => route.fulfill({
    status: 500, contentType: 'application/json', body: JSON.stringify({ detail: '模拟服务端错误' }),
  }));
  await failPage.goto(`${BASE}/#/admin/system`);
  await failPage.waitForSelector('text=加载失败（HTTP 500）', { timeout: 20000 });
  ok('state.c16_failure_shown', await failPage.isVisible('text=加载失败（HTTP 500）'), 'C16 failure');
  await failPage.unroute('**/api/admin/system/worker-throughput*');
  await failPage.locator('.chart-card', { hasText: 'C16' }).locator('.act.small').click();
  await failPage.waitForFunction((need) => document.querySelectorAll('.echart canvas').length >= need, expectedSystemCharts, { timeout: 20000 });
  ok('state.c16_retry_recovers', (await failPage.locator('.chart-card', { hasText: 'C16' }).locator('.echart canvas').count()) === 1, 'C16 recovered');
  await failPage.close();

  fs.writeFileSync('results/p4_admin_4_ui_results.json', JSON.stringify({ results, total: results.length }, null, 1));
  const fails = results.filter((r) => !r.pass).length;
  console.log(`=== P4-Admin-4 UI: ${results.length - fails} passed / ${fails} failed ===`);
  await browser.close();
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error('ERROR:', e.message); process.exit(2); });
