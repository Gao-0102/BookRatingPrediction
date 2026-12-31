// P4-Admin-3 管理员后台核心可视化页面 UI 测试（playwright-core + 本机 Chrome headless）
// 用法：node test_p4_admin_3_ui.cjs <admin_username> <password>
// 覆盖任务书 §八 测试要求 1-10：5 页面、12 张 P0 图表数值与真实 API 一致、空态/失败态、
// 401/403、语义与热门回退不混淆、切换页面无重复实例/无控制台错误、刷新后路由正常、用户端不受影响。
const { chromium } = require('playwright-core');
const fs = require('fs');

const BASE = 'http://127.0.0.1:18080';
const username = process.argv[2];
const password = process.argv[3];
if (!username || !password) { console.error('usage: node test_p4_admin_3_ui.cjs <username> <password>'); process.exit(2); }

const results = [];
const ok = (name, cond, detail = '') => {
  results.push({ name, pass: !!cond, detail });
  console.log(`[${cond ? 'PASS' : 'FAIL'}] ${name}` + (cond ? '' : ` — ${detail}`));
};
const fmt = (n) => Number(n).toLocaleString('zh-CN');

async function apiGet(page, path) {
  return page.evaluate(async (p) => {
    const r = await fetch('/api/admin' + p);
    if (!r.ok) throw new Error('api ' + p + ' status ' + r.status);
    return r.json();
  }, path);
}

// 读取图表容器的 data-ec-option（EChart.vue 渲染时写入）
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
const approx = (a, b, eps = 1e-6) => Math.abs(Number(a) - Number(b)) <= eps;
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

  // ============================================================ C1 管理总览
  await page.goto(`${BASE}/#/admin/overview`);
  await page.waitForSelector('.c1-card', { timeout: 20000 });
  const ov = await apiGet(page, '/overview');
  const c1Count = await page.locator('.c1-card').count();
  ok('C1.six_cards', c1Count === 6, `count=${c1Count}`);
  const ovText = await text(page, '.admin-page');
  ok('C1.users_books_events_batches',
    ovText.includes(fmt(ov.platform_users)) && ovText.includes(fmt(ov.bx_books))
    && ovText.includes(fmt(ov.behavior_events.total)) && ovText.includes(fmt(ov.rec_batches)),
    `api=${ov.platform_users}/${ov.bx_books}/${ov.behavior_events.total}/${ov.rec_batches}`);
  const rateStr = (ov.tasks.executed_terminal_success_rate * 100).toFixed(1) + '%';
  ok('C1.terminal_success_rate', ovText.includes(rateStr), `expect ${rateStr}`);
  ok('C1.five_status_and_merged_not_in_rate',
    ovText.includes(`success ${fmt(ov.tasks.success)}`) && ovText.includes(`failed ${fmt(ov.tasks.failed)}`)
    && ovText.includes(`merged ${fmt(ov.tasks.merged)}`)
    && ovText.includes(`pending ${fmt(ov.tasks.pending)}`) && ovText.includes(`processing ${fmt(ov.tasks.processing)}`)
    && ovText.includes('不计入成功率'),
    'status chips / note');
  const lastSent = String(ov.worker_activity.last_sent_at || '').replace('T', ' ').slice(0, 19);
  ok('C1.worker_last_sent_time', ovText.includes(lastSent), `expect ${lastSent}`);
  ok('C1.worker_no_alive_claim', ovText.includes('不给出「运行中/已停止」判断'), 'honest note');

  // ============================================================ C2 + C3 数据分析
  await page.goto(`${BASE}/#/admin/data`);
  await waitCharts(page, 2);
  const pipe = await apiGet(page, '/data/pipeline');
  const dist = await apiGet(page, '/data/rating-distribution');
  const dataText = await text(page, '.admin-page');
  const dataTitles = await page.$$eval('.cc-title', (els) => els.map((e) => e.textContent));
  ok('C2.title_present', dataTitles.some((t) => t.includes('C2') && t.includes('数据管线规模')), dataTitles.join(' | '));
  ok('C3.title_present', dataTitles.some((t) => t.includes('C3') && t.includes('评分分布')), dataTitles.join(' | '));
  const dataOpts = await chartOpts(page);
  // C2 漏斗各条数值 == etl_metrics 记账值
  const etl = {}; pipe.pipeline.forEach((r) => { etl[r.metric_name] = Number(r.metric_value); });
  const funnelSeries = dataOpts[0].series[0].data.map((d) => (typeof d === 'object' ? d.value : d));
  ok('C2.funnel_values_match_api',
    approx(funnelSeries[0], etl.ratings_in_raw) && approx(funnelSeries[1], etl.ratings_implicit_0_dropped)
    && approx(funnelSeries[2], etl.ratings_explicit_1_10) && approx(funnelSeries[3], etl.ratings_unmatched_isbn)
    && approx(funnelSeries[4], etl.ratings_joined_clean),
    JSON.stringify(funnelSeries));
  const ol = pipe.pipeline.filter((r) => r.stage === 'ol_raw2clean').reduce((a, r) => (a[r.metric_name] = Number(r.metric_value), a), {});
  ok('C2.ol_separate_card', dataText.includes(fmt(ol.rows_in_raw)) && /不与 BX 混为同一序列/.test(dataText),
    `ol.rows_in_raw=${ol.rows_in_raw}`);
  // C3 分布柱值 == API distribution
  const keys = Object.keys(dist.distribution).sort((a, b) => Number(a) - Number(b));
  const barVals = dataOpts[1].series[0].data;
  ok('C3.distribution_match_api', keys.length === barVals.length && keys.every((k, i) => approx(barVals[i], dist.distribution[k])),
    `apiTotal=${dist.total}`);
  ok('C3.total_in_card', dataText.includes(fmt(dist.total)), `total=${dist.total}`);

  // ============================================================ C6 + C7 + C8 用户行为
  await page.goto(`${BASE}/#/admin/behavior`);
  await waitCharts(page, 4);
  const typeRes = await apiGet(page, '/behavior/type-distribution');
  const behText = await text(page, '.admin-page');
  const behOpts = await chartOpts(page);
  // C6: 堆叠柱按用户空间的值 == API
  const c6 = behOpts[0];
  const platformSeries = c6.series.find((s) => s.name.includes('platform_user_id')).data;
  const bxSeries = c6.series.find((s) => s.name.includes('bx_user_id')).data;
  const evTypes = Object.keys(typeRes.event_counts);
  const expPlat = evTypes.map((k) => typeRes.event_counts[k].by_user_type.platform_user_id || 0);
  const expBx = evTypes.map((k) => typeRes.event_counts[k].by_user_type.bx_user_id || 0);
  ok('C6.stacked_bar_match_api',
    platformSeries.reduce((a, b) => a + b, 0) === expPlat.reduce((a, b) => a + b, 0)
    && bxSeries.reduce((a, b) => a + b, 0) === expBx.reduce((a, b) => a + b, 0),
    `plat=${platformSeries.reduce((a, b) => a + b, 0)} bx=${bxSeries.reduce((a, b) => a + b, 0)}`);
  ok('C6.effective_states_shown',
    behText.includes(fmt(typeRes.effective_states.favorite_active))
    && behText.includes(fmt(typeRes.effective_states.current_rating_set))
    && behText.includes(fmt(typeRes.effective_states.interest_state_changes))
    && behText.includes(fmt(typeRes.recommendation_tasks_total)),
    JSON.stringify(typeRes.effective_states));
  ok('C6.caliber_note_visible', behText.includes('click_recommendation') && behText.includes('测试流量'), 'note');
  // C7: 读取输入框日期 → 与同参数 API 对比
  const dateInputs = await page.$$eval('.filter-row input[type=date]', (els) => els.map((e) => e.value));
  const trendApi = await apiGet(page, `/behavior/daily-trend?from=${dateInputs[0]}&to=${dateInputs[1]}`);
  const c7 = behOpts[1];
  const days = c7.xAxis.data;
  const totalSeries = c7.series.find((s) => s.name === '当日合计');
  ok('C7.trend_days_match_api',
    days.length === Object.keys(trendApi.trend).length && days.every((d) => d in trendApi.trend),
    `ui=${days.length} api=${Object.keys(trendApi.trend).length}`);
  ok('C7.trend_totals_match_api',
    !!totalSeries && days.every((d, i) => approx(totalSeries.data[i], trendApi.daily_totals[d])),
    'total series');
  ok('C7.event_time_note', behText.includes('event_time') && behText.includes('晚到事件会回填'), 'note');
  // C8: 全局聚合
  const io = await apiGet(page, '/interest-overview');
  ok('C8.kpi_match_api',
    behText.includes(fmt(io.effective_favorites_total)) && behText.includes(fmt(io.effective_ratings_total))
    && behText.includes(fmt(io.state_users)),
    JSON.stringify([io.effective_favorites_total, io.effective_ratings_total, io.state_users]));
  const c8hist = behOpts[2].series[0].data;
  const hKeys = Object.keys(io.state_version.histogram);
  ok('C8.histogram_match_api', hKeys.every((k, i) => approx(c8hist[i], io.state_version.histogram[k])), JSON.stringify(c8hist));
  ok('C8.profile_status_empty_honest',
    io.profile_status_distribution.empty ? /profile_status.*未被写入|字段未被使用|未被写入/.test(behText) : true,
    `profile_empty=${io.profile_status_distribution.empty}`);
  ok('C8.global_scope_note', io.scope_note && behText.includes(io.scope_note.trim().slice(0, 12)), 'scope note');

  // ============================================================ C9 + C10 + C11 + C13 推荐模型
  await page.goto(`${BASE}/#/admin/models`);
  await waitCharts(page, 6);
  const ev = await apiGet(page, '/models/eval-summary');
  const dyne = await apiGet(page, '/models/dynamic-eval');
  const reg = await apiGet(page, '/models/registry');
  const src = await apiGet(page, '/rec/source-composition');
  const mText = await text(page, '.admin-page');
  const mOpts = await chartOpts(page);
  ok('C9.group_titles', mText.includes('分组 A') && mText.includes('分组 B') && mText.includes('分组 C') && mText.includes('指标不可跨组比较'), 'groups');
  const findModel = (tt, id) => (ev.by_task_type[tt] || []).find((m) => m.model_id === id);
  const bias = findModel('rating_prediction', 'rating.bias');
  ok('C9.rating_table_match_api', mText.includes(bias.metrics.test.MAE.toFixed(4)) && mText.includes(bias.metrics.test.R2.toFixed(4)),
    `bias MAE=${bias.metrics.test.MAE}`);
  const lg = findModel('topk_recommendation', 'rec.lightgcn');
  ok('C9.topk_table_match_api', mText.includes(lg.metrics.test['Recall@20'].toFixed(4)) && mText.includes(lg.metrics.test['NDCG@20'].toFixed(4)),
    `lg recall=${lg.metrics.test['Recall@20']}`);
  // C9 topk 图（第 3 个图）数值 == API
  const topkChart = mOpts[2];
  const lgIdx = topkChart.xAxis.data.indexOf('LightGCN');
  ok('C9.topk_chart_match_api', lgIdx >= 0
    && approx(topkChart.series[0].data[lgIdx], lg.metrics.test['Recall@20'])
    && approx(topkChart.series[1].data[lgIdx], lg.metrics.test['NDCG@20']),
    `idx=${lgIdx}`);
  // C10 动态语义 vs 热门
  ok('C10.badge_not_baseline', mText.includes('未达基线') && mText.includes('未达热门基线'), 'badge');
  ok('C10.no_overclaim_wording', !/优于基线|已上线可用|优于热门/.test(mText), 'must not claim');
  const dynChart = mOpts[3];
  ok('C10.chart_match_api',
    approx(dynChart.series[0].data[0], dyne.dynamic_semantic.hit_rate_at_k)
    && approx(dynChart.series[1].data[0], dyne.popularity_baseline.hit_rate_at_k),
    `dyn=${dynChart.series[0].data[0]} pop=${dynChart.series[1].data[0]}`);
  ok('C10.registry_online_usable_0', /online_usable\s*=\s*0/.test(mText), 'registry consistency');
  // C11 登记表
  const regRows = await page.locator('.reg-table > tbody > tr:not(.ev-row)').count();
  ok('C11.rows_match_api', regRows === reg.total, `ui=${regRows} api=${reg.total}`);
  const zeroCol = await page.$$eval('.reg-table > tbody > tr:not(.ev-row) td.num b', (els) => els.map((e) => e.textContent.trim()));
  ok('C11.online_usable_all_zero', zeroCol.length === reg.total && zeroCol.every((v) => v === '0'), zeroCol.slice(0, 5).join(','));
  // 展开事件流
  const evBtns = page.locator('.reg-table .act.small.ghost');
  await evBtns.first().click();
  await page.waitForSelector('.ev-row', { timeout: 5000 });
  ok('C11.event_stream_expand', await page.locator('.ev-row').count() === 1, 'expand');
  await evBtns.first().click();
  ok('C11.event_stream_collapse', await page.locator('.ev-row').count() === 0, 'collapse');
  // C13 来源构成
  const donut = mOpts[4];
  const classed = src.classified;
  ok('C13.donut_semantic_vs_fallback',
    donut.series[0].data[0].value === classed.semantic_personalized_items
    && donut.series[0].data[1].value === classed.popular_fallback_items
    && /语义个性化/.test(donut.series[0].data[0].name) && /热门回退/.test(donut.series[0].data[1].name),
    JSON.stringify(donut.series[0].data));
  ok('C13.fallback_reason_visible',
    classed.popular_fallback_items === 0 || (mText.includes('no_effective_semantic_interest') && mText.includes(fmt(classed.popular_fallback_items))),
    'fallback detail table');
  const batchChart = mOpts[5];
  const batchVals = batchChart.series[0].data.map((d) => (typeof d === 'object' ? d.value : d));
  ok('C13.batch_chart_match_api',
    batchVals.length === src.batch_level.length
    && batchVals[0] === src.batch_level[0].batches,
    JSON.stringify(batchVals));

  // ============================================================ C14 + C15 系统运行
  await page.goto(`${BASE}/#/admin/system`);
  await waitCharts(page, 2);
  const ts = await apiGet(page, '/system/task-status');
  const tl = await apiGet(page, '/system/task-latency');
  const sText = await text(page, '.admin-page');
  const sOpts = await chartOpts(page);
  const pie = sOpts[0].series[0].data;
  ok('C14.pie_match_api',
    pie[0].value === ts.success && pie[1].value === ts.failed && pie[2].value === ts.merged
    && pie[3].value === ts.pending && pie[4].value === ts.processing,
    JSON.stringify(pie.map((p) => p.value)));
  ok('C14.merged_neutral_not_failed', sText.includes('正常去重终态') && sText.includes(fmt(ts.merged))
    && pie[2].itemStyle.color === '#94a3b8', 'merged gray');
  ok('C15.bars_match_api',
    approx(sOpts[1].series[0].data[0], tl.success_merged.p50_s) && approx(sOpts[1].series[0].data[1], tl.success_merged.p95_s)
    && approx(sOpts[1].series[0].data[2], tl.success_merged.max_s),
    JSON.stringify(sOpts[1].series[0].data));
  ok('C15.over60_state', tl.success_merged.over_60s.length || tl.failed.over_60s.length
    ? sText.includes('超过 60 秒') : sText.includes('无超过 60 秒的任务'), 'over60');
  ok('C15.latency_definition', sText.includes('非纯计算耗时') && sText.includes('failed'), 'note');

  // ============================================================ 空态 / 失败态（路由拦截）
  const errPage = await ctx.newPage();
  errPage.setDefaultTimeout(30000);
  await errPage.route('**/api/admin/data/rating-distribution', (route) => route.fulfill({
    status: 500, contentType: 'application/json', body: JSON.stringify({ detail: '模拟服务端错误' }),
  }));
  await errPage.goto(`${BASE}/#/admin/data`);
  await errPage.waitForSelector('text=加载失败（HTTP 500）', { timeout: 20000 });
  ok('state.api_failure_shown', await errPage.isVisible('text=加载失败（HTTP 500）'), 'error card');
  ok('state.api_failure_has_retry', await errPage.isVisible('.chart-card .act.small'), 'retry btn');
  await errPage.unroute('**/api/admin/data/rating-distribution');
  await errPage.locator('.chart-card .act.small').first().click();
  await errPage.waitForFunction(() => document.querySelectorAll('.echart canvas').length >= 2, null, { timeout: 20000 });
  ok('state.api_retry_recovers', true, 'recovered');

  // 空数据状态：拦截 type-distribution 返回空结构
  const emptyPage = await ctx.newPage();
  emptyPage.setDefaultTimeout(30000);
  await emptyPage.route('**/api/admin/behavior/type-distribution', (route) => route.fulfill({
    status: 200, contentType: 'application/json',
    body: JSON.stringify({
      generated_at: '2026-12-31T00:00:00', time_range: { note: '全量累计' }, event_counts: {}, event_total: 0,
      effective_states: { favorite_active: 0, current_rating_set: 0, interest_state_changes: 0 },
      recommendation_tasks_total: 0, caliber_note: '', empty: true,
    }),
  }));
  await emptyPage.goto(`${BASE}/#/admin/behavior`);
  await emptyPage.waitForSelector('text=暂无行为事件（空结果）', { timeout: 20000 });
  ok('state.empty_data_shown', await emptyPage.isVisible('text=暂无行为事件（空结果）'), 'empty text');
  ok('state.empty_renders_other_cards', (await emptyPage.locator('.chart-card').count()) === 3, 'other cards still render');

  // 403 拦截（已登录管理员但接口声称无权限 → 展示无权限文案）
  const p403 = await ctx.newPage();
  p403.setDefaultTimeout(30000);
  await p403.route('**/api/admin/overview', (route) => route.fulfill({
    status: 403, contentType: 'application/json', body: JSON.stringify({ detail: '需要管理员权限' }),
  }));
  await p403.goto(`${BASE}/#/admin/overview`);
  await p403.waitForSelector('text=403 无权限', { timeout: 20000 });
  ok('state.403_message_shown', await p403.isVisible('text=403 无权限'), '403 state');

  // 真实未登录 401 引导：新 context 无 Cookie
  const anonCtx = await browser.newContext();
  const anonPage = await anonCtx.newPage();
  await anonPage.goto(`${BASE}/#/admin/overview`);
  await anonPage.waitForSelector('.admin-card', { timeout: 15000 });
  ok('state.401_login_guide', /需要登录/.test(await anonPage.textContent('.admin-card')), 'login guide');
  await anonCtx.close();

  // 真实非管理员 403 页：新 context 注册普通用户
  const userCtx = await browser.newContext();
  const userPage = await userCtx.newPage();
  await userPage.goto(`${BASE}/#/`);
  const un2 = `p4a3vis${Date.now() % 1000000}`;
  const regSt = await userPage.evaluate(async (un) => {
    const r = await fetch('/api/auth/register', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: un, password: 'visitor12345' }) });
    return r.status;
  }, un2);
  await userPage.goto(`${BASE}/#/admin/overview`);
  await userPage.waitForSelector('.admin-card', { timeout: 15000 });
  ok('state.user_403_page', regSt === 200 && /403/.test(await userPage.textContent('.admin-card')), `regSt=${regSt}`);
  fs.writeFileSync('p4_admin_3_ui_visitor.json', JSON.stringify({ username: un2 }));
  await userCtx.close();

  // ============================================================ 实例不重复 / 刷新 / 用户端
  // 页面来回切换后实例数量稳定
  for (let i = 0; i < 2; i++) {
    await page.goto(`${BASE}/#/admin/overview`);
    await page.waitForSelector('.c1-card');
    await page.goto(`${BASE}/#/admin/data`);
    await waitCharts(page, 2);
  }
  const instCount = await page.evaluate(() => document.querySelectorAll('div[_echarts_instance_]').length);
  ok('inst.no_duplicate_after_switching', instCount === 3, `instances=${instCount}`);

  // 刷新后管理员路由正常
  await page.goto(`${BASE}/#/admin/models`);
  await waitCharts(page, 6);
  await page.reload();
  await page.waitForSelector('.admin-side', { timeout: 20000 });
  await waitCharts(page, 6);
  ok('route.refresh_admin_ok', (await page.locator('.admin-title').textContent()).trim() === '推荐模型分析', 'reload');
  ok('route.hash_preserved', page.url().includes('#/admin/models'), page.url());

  // 用户端统一导航不受影响（阶段 B 重构后）
  await page.goto(`${BASE}/#/`);
  await page.waitForSelector('.user-shell .user-nav', { timeout: 15000 });
  const navCount = await page.locator('.user-nav a').count();
  ok('user_end.nav_intact', navCount >= 5, `nav_links=${navCount}`);

  ok('console.no_errors', consoleErrors.length === 0, consoleErrors.slice(0, 3).join(' || '));

  fs.writeFileSync('results/p4_admin_3_ui_results.json', JSON.stringify({ results, total: results.length }, null, 1));
  const fails = results.filter((r) => !r.pass).length;
  console.log(`=== P4-Admin-3 UI: ${results.length - fails} passed / ${fails} failed ===`);
  await browser.close();
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error('ERROR:', e.message); process.exit(2); });
