// 用户端重构 阶段 B UI 测试（playwright-core + 本机 Chrome headless）
// 用法：node test_user_portal_stage_b_ui.cjs <user> <user_pw> <admin> <admin_pw> <reg_user>
// 覆盖：未登录首页（真实书目/搜索入口/导航/CTA）、登录注册页、普通用户登录首页
// （推荐/兴趣真实空态 + G2 缺口说明 + 真实热门书目）、个人中心、退出、注册流程、
// 管理员登录跳转管理端并可从用户端入口返回、移动端适配、控制台/网络零错误。
const { chromium } = require('playwright-core');
const fs = require('fs');
const path = require('path');

const BASE = 'http://127.0.0.1:18080';
const [userName, userPw, adminName, adminPw, regName] = process.argv.slice(2);
if (!userName || !userPw || !adminName || !adminPw || !regName) {
  console.error('usage: node test_user_portal_stage_b_ui.cjs <user> <user_pw> <admin> <admin_pw> <reg_user>');
  process.exit(2);
}

const OUT_DIR = path.resolve('../model_datasets/user_portal/reports');
const SHOT_DIR = path.join(OUT_DIR, 'screenshots');
const RESULT_DIR = path.join(OUT_DIR, 'results');
fs.mkdirSync(SHOT_DIR, { recursive: true });
fs.mkdirSync(RESULT_DIR, { recursive: true });

const results = [];
const ok = (name, cond, detail = '') => {
  results.push({ name, pass: !!cond, detail });
  console.log(`[${cond ? 'PASS' : 'FAIL'}] ${name}` + (cond ? '' : ` — ${detail}`));
};
const fmt = (n) => Number(n).toLocaleString('en-US');

function track(page) {
  const bad = [];
  const stepRef = { v: 'init' };
  page.on('console', (m) => { if (m.type() === 'error') bad.push(`console: ${m.text()}`); });
  page.on('pageerror', (e) => bad.push(`pageerror: ${e.message}`));
  page.on('response', (r) => {
    if (r.status() >= 400) bad.push(`http ${r.status()} ${new URL(r.url()).pathname}${new URL(r.url()).search} step=${bad.step || ''} @${page.url().split('#')[1] || ''}`);
  });
  bad.step = '';
  return bad;
}

(async () => {
  const browser = await chromium.launch({
    channel: 'chrome', headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });

  // ============================================================ 未登录用户
  let ctx = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  let page = await ctx.newPage();
  page.setDefaultTimeout(30000);
  let bad = track(page);

  await page.goto(`${BASE}/#/`);
  await page.waitForSelector('.user-shell .user-nav', { timeout: 15000 });
  await page.waitForSelector('[data-testid="book-card"]', { timeout: 20000 });

  const navLabels = await page.locator('.user-nav a').allTextContents();
  ok('guest.nav_5_links',
    navLabels.length === 5 && ['首页', '图书库', '智能预测', '为我推荐', '我的书架'].every((t, i) => navLabels[i].trim() === t),
    JSON.stringify(navLabels));
  const loginCta = page.locator('[data-testid="nav-login"]');
  ok('guest.login_cta', await loginCta.isVisible() && (await loginCta.textContent()).includes('登录 / 注册'), '');
  ok('guest.no_admin_entry', (await page.locator('[data-testid="admin-entry"]').count()) === 0, '');
  ok('guest.hero_cta', await page.locator('[data-testid="home-login"]').isVisible()
    && await page.locator('[data-testid="home-register"]').isVisible(), '');
  ok('guest.search_entry', await page.locator('[data-testid="search-input"]').isVisible()
    && await page.locator('[data-testid="search-btn"]').isVisible(), '');

  const booksApi = await page.evaluate(async () => {
    const r = await fetch('/api/books?page=1&size=8'); return r.json();
  });
  const cards = page.locator('[data-testid="book-card"]');
  const cardCount = await cards.count();
  const firstCardTitle = (await cards.first().locator('[data-testid="book-title"]').textContent()).trim();
  const firstCardText = await cards.first().textContent();
  const first = booksApi.items[0];
  ok('guest.books_match_api',
    cardCount === booksApi.items.length && cardCount === 8
    && firstCardTitle === first.title
    && firstCardText.includes(Number(first.avg_rating).toFixed(2))
    && firstCardText.includes(fmt(first.rating_cnt))
    && firstCardText.includes('Book-Crossing 书目'),
    `cards=${cardCount} title="${firstCardTitle}" expect="${first.title}"`);
  const h1 = (await page.textContent('h1')).trim();
  ok('guest.hero_total_from_api', h1.includes(fmt(booksApi.total)), h1);
  const footText = await page.textContent('.user-foot');
  ok('guest.footer_sources', footText.includes('Book-Crossing') && footText.includes('Open Library'), '');
  await page.screenshot({ path: path.join(SHOT_DIR, 'stage_b_01_guest_home.png'), fullPage: true });

  // 搜索入口 → 阶段 B 图书库框架页（关键词已带入）
  await page.locator('[data-testid="search-input"]').fill('Harry');
  await page.locator('[data-testid="search-btn"]').click();
  await page.waitForFunction(() => location.hash.startsWith('#/library'), null, { timeout: 10000 });
  await page.waitForSelector('[data-testid="library-kw"]', { timeout: 10000 });
  const libKw = (await page.textContent('[data-testid="library-kw"]')).trim();
  const libHash = await page.evaluate(() => location.hash);
  ok('guest.search_navigates_library', libHash.includes('kw=Harry') && libKw.includes('Harry'), `${libHash} | ${libKw}`);
  const libText = await page.textContent('.shell-page');
  ok('library.shell_honest', /阶段 B 框架页/.test(libText) && /阶段 C/.test(libText) && /不展示任何模拟书目/.test(libText), '');

  // 其余框架页如实说明缺口与能力边界（不伪造）
  const shells = [
    ['/predict/reputation', ['G4', '不会用规则排序', 'online_usable=0']],
    ['/predict/personal', ['G5', '禁止将平台用户 ID 与 BX 用户 ID 混用', '不会把热门均分']],
    ['/recommend', ['阶段 D', '不以热门回退冒充个性化语义推荐']],
    ['/my-books', ['G2', '不展示任何模拟数据']],
    ['/onboarding', ['G1', '不使用 localStorage 冒充持久化']],
  ];
  let shellOk = true; const shellBad = [];
  for (const [p, needles] of shells) {
    await page.goto(`${BASE}/#${p}`);
    await page.waitForSelector('[data-testid="stage-shell"]', { timeout: 10000 });
    const t = await page.textContent('[data-testid="stage-shell"]');
    if (!needles.every((n) => t.includes(n))) { shellOk = false; shellBad.push(`${p}: ${needles.filter((n) => !t.includes(n))}`); }
  }
  ok('shells.honest_boundaries', shellOk, shellBad.join(' ; '));

  bad.step = 'after_guest';
  // ============================================================ 登录页（含错误反馈）
  bad.step = 'login_page';
  await page.goto(`${BASE}/#/login`);
  await page.waitForSelector('.auth-card', { timeout: 10000 });
  ok('login.form_fields', await page.locator('input[autocomplete="username"]').isVisible()
    && await page.locator('input[autocomplete="current-password"]').isVisible()
    && (await page.locator('form button[type="submit"]').textContent()).includes('登录'), '');
  await page.screenshot({ path: path.join(SHOT_DIR, 'stage_b_02_login.png'), fullPage: true });

  await page.locator('input[autocomplete="username"]').fill(userName);
  await page.locator('input[autocomplete="current-password"]').fill('wrongpass123');
  await page.locator('form button[type="submit"]').click();
  await page.waitForSelector('.auth-card .err', { timeout: 10000 });
  ok('login.error_feedback', (await page.textContent('.auth-card .err')).trim().length > 0, '');
  // 错误密码场景的 401 为预期失败反馈，不计入控制台/网络零错误断言
  for (let i = bad.length - 1; i >= 0; i--) if (bad[i].includes('401')) bad.splice(i, 1);

  bad.step = 'login_ok';
  await page.locator('input[autocomplete="current-password"]').fill(userPw);
  await page.locator('form button[type="submit"]').click();
  await page.waitForSelector('[data-testid="user-name"]', { timeout: 15000 });
  await page.waitForSelector('[data-testid="book-card"]', { timeout: 20000 });
  await page.waitForSelector('[data-testid="rec-empty"]', { timeout: 15000 });
  await page.waitForSelector('[data-testid="interest-empty"]', { timeout: 15000 });
  ok('login.user_lands_home', (await page.evaluate(() => location.hash)) === '#/', await page.evaluate(() => location.hash));

  bad.step = 'user_home';
  // ============================================================ 普通用户已登录首页
  const me = await page.evaluate(async () => (await fetch('/api/auth/me')).json());
  const userShown = (await page.textContent('[data-testid="user-name"]')).trim();
  const homeH1 = (await page.textContent('h1')).trim();
  ok('user.welcome_from_session',
    me.authenticated && me.role === 'user'
    && userShown === (me.display_name || me.username)
    && homeH1.includes(me.display_name || me.username),
    `me=${JSON.stringify(me)} h1=${homeH1}`);
  ok('user.no_admin_entry', (await page.locator('[data-testid="admin-entry"]').count()) === 0, '');

  // 推荐与兴趣：如实展示空态，与真实 API 一致
  // 用 Playwright APIRequestContext（共享浏览器上下文 Cookie）做 API 对照，
  // 避免测试自身的 404 探针被页面的控制台/网络监听误计为应用错误。
  const recResp = await ctx.request.get(`${BASE}/api/me/recommendations?top_k=3`);
  const intResp = await ctx.request.get(`${BASE}/api/me/interest`);
  const apiState = {
    recStatus: recResp.status(), interestStatus: intResp.status(), interest: await intResp.json(),
  };
  const recEmptyText = await page.textContent('[data-testid="rec-empty"]');
  const interestEmptyText = await page.textContent('[data-testid="interest-empty"]');
  ok('user.recommend_empty_matches_api',
    apiState.recStatus === 404 && /暂无个性化推荐批次/.test(recEmptyText) && /Worker/.test(recEmptyText),
    `api=${apiState.recStatus}`);
  ok('user.interest_empty_matches_api',
    apiState.interestStatus === 200 && !apiState.interest.state_version
    && /尚无行为兴趣/.test(interestEmptyText),
    JSON.stringify(apiState.interest).slice(0, 120));
  const gapText = await page.textContent('[data-testid="gap-recent"]');
  ok('user.recent_activity_gap_honest',
    /G2/.test(gapText) && /尚未提供/.test(gapText) && /不展示任何模拟活动记录/.test(gapText), '');

  const userCards = page.locator('.books-section [data-testid="book-card"]');
  const userCardCount = await userCards.count();
  const userFirstTitle = (await userCards.first().locator('[data-testid="book-title"]').textContent()).trim();
  ok('user.hot_books_real', userCardCount === 8 && userFirstTitle === first.title,
    `count=${userCardCount} first="${userFirstTitle}"`);
  const predictLinks = await page.locator('.predict-link').count();
  ok('user.predict_entries', predictLinks === 2, `count=${predictLinks}`);
  await page.screenshot({ path: path.join(SHOT_DIR, 'stage_b_03_user_home.png'), fullPage: true });

  bad.step = 'profile';
  // 个人中心：真实账号信息，不泄露敏感字段
  await page.goto(`${BASE}/#/profile`);
  await page.waitForSelector('[data-testid="profile-page"]', { timeout: 10000 });
  const pUser = (await page.textContent('[data-testid="profile-username"]')).trim();
  const pId = (await page.textContent('[data-testid="profile-id"]')).trim();
  const pRole = (await page.textContent('[data-testid="profile-role"]')).trim();
  const pText = await page.textContent('[data-testid="profile-page"]');
  ok('profile.real_account_info',
    pUser === me.username && pId === String(me.platform_user_id) && pRole === '普通用户'
    && /我的兴趣/.test(pText) && /我的书架/.test(pText) && /兴趣引导/.test(pText),
    `user=${pUser} id=${pId} role=${pRole}`);
  ok('profile.no_sensitive_fields',
    !/pbkdf2/i.test(pText) && !/password_hash/i.test(pText) && !/session_token/i.test(pText)
    && (await page.locator('[data-testid="profile-admin-entry"]').count()) === 0,
    'sensitive/hidden admin entry');
  await page.screenshot({ path: path.join(SHOT_DIR, 'stage_b_04_profile.png'), fullPage: true });

  // 退出登录 + 刷新后无残留会话
  await page.locator('[data-testid="profile-logout"]').click();
  await page.waitForSelector('[data-testid="nav-login"]', { timeout: 10000 });
  await page.reload();
  await page.waitForSelector('.user-shell .user-nav', { timeout: 10000 });
  await page.waitForSelector('[data-testid="nav-login"]', { timeout: 10000 });
  ok('logout.persists_after_reload', (await page.locator('[data-testid="user-name"]').count()) === 0, '');

  bad.step = 'register';
  // ============================================================ UI 注册流程
  await page.goto(`${BASE}/#/register`);
  await page.waitForSelector('.auth-card', { timeout: 10000 });
  ok('register.mode_fields',
    await page.locator('input[autocomplete="username"]').isVisible()
    && (await page.locator('input[placeholder="确认密码"]').count()) === 1
    && (await page.locator('form button[type="submit"]').textContent()).includes('注册'), '');
  await page.locator('input[autocomplete="username"]').fill(regName);
  await page.locator('input[autocomplete="new-password"]').first().fill('stageb123456');
  await page.locator('input[placeholder="确认密码"]').fill('stageb123456');
  await page.locator('input[placeholder="昵称（可选）"]').fill('测试读者');
  await page.screenshot({ path: path.join(SHOT_DIR, 'stage_b_05_register.png'), fullPage: true });
  await page.locator('form button[type="submit"]').click();
  await page.waitForSelector('[data-testid="user-name"]', { timeout: 15000 });
  const regShown = (await page.textContent('[data-testid="user-name"]')).trim();
  const regMe = await page.evaluate(async () => (await fetch('/api/auth/me')).json());
  bad.step = 'registered_home';
  ok('register.auto_login_home',
    regMe.authenticated && regMe.username === regName && regMe.role === 'user'
    && regShown === '测试读者' && (await page.evaluate(() => location.hash)) === '#/',
    `me=${JSON.stringify(regMe)} shown=${regShown}`);
  bad.step = 'post_register_logout';
  await page.locator('[data-testid="logout-btn"]').click();
  await page.waitForSelector('[data-testid="nav-login"]', { timeout: 10000 });
  ok('logout.header_button', (await page.locator('[data-testid="user-name"]').count()) === 0, '');

  ok('guest_user.no_console_or_net_errors', bad.length === 0, bad.slice(0, 5).join(' || '));
  await ctx.close();

  // ============================================================ 管理员登录 → 管理端 → 返回用户端入口
  ctx = await browser.newContext({ viewport: { width: 1440, height: 960 } });
  page = await ctx.newPage();
  page.setDefaultTimeout(30000);
  bad = track(page);
  await page.goto(`${BASE}/#/login`);
  await page.waitForSelector('.auth-card', { timeout: 10000 });
  await page.locator('input[autocomplete="username"]').fill(adminName);
  await page.locator('input[autocomplete="current-password"]').fill(adminPw);
  await page.locator('form button[type="submit"]').click();
  await page.waitForSelector('.admin-side', { timeout: 15000 });
  ok('admin.login_redirects_admin',
    (await page.evaluate(() => location.hash)) === '#/admin/overview'
    && (await page.locator('.admin-title').textContent()).trim() === '管理总览'
    && (await page.locator('.admin-nav-item').count()) === 5,
    await page.evaluate(() => location.hash));
  await page.locator('.admin-side button', { hasText: '返回普通用户端' }).click();
  await page.waitForSelector('.user-shell .user-nav', { timeout: 10000 });
  await page.waitForSelector('[data-testid="admin-entry"]', { timeout: 10000 });
  ok('admin.user_entry_visible', (await page.locator('[data-testid="admin-entry"]').textContent()).includes('管理端'), '');
  await page.locator('[data-testid="admin-entry"]').click();
  await page.waitForSelector('.admin-side', { timeout: 10000 });
  ok('admin.entry_returns_admin', (await page.evaluate(() => location.hash)) === '#/admin/overview',
    await page.evaluate(() => location.hash));
  ok('admin.no_console_or_net_errors', bad.length === 0, bad.slice(0, 5).join(' || '));
  await ctx.close();

  // ============================================================ 移动端适配（390×844）
  ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
  page = await ctx.newPage();
  page.setDefaultTimeout(30000);
  bad = track(page);
  await page.goto(`${BASE}/#/`);
  await page.waitForSelector('[data-testid="book-card"]', { timeout: 20000 });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  ok('mobile.no_horizontal_overflow', overflow <= 1, `overflow=${overflow}`);
  ok('mobile.nav_and_search_visible',
    await page.locator('.user-nav').isVisible() && await page.locator('[data-testid="search-input"]').isVisible(), '');
  await page.screenshot({ path: path.join(SHOT_DIR, 'stage_b_06_mobile_home.png'), fullPage: false });
  ok('mobile.no_console_or_net_errors', bad.length === 0, bad.slice(0, 5).join(' || '));
  await ctx.close();

  await browser.close();
  const fails = results.filter((r) => !r.pass).length;
  const payload = {
    stage: 'user_portal_stage_b', generated_at: new Date().toISOString(),
    total: results.length, passed: results.length - fails, failed: fails, results,
  };
  fs.writeFileSync(path.join(RESULT_DIR, 'stage_b_ui_results.json'), JSON.stringify(payload, null, 1));
  console.log(`=== Stage B UI: ${results.length - fails} passed / ${fails} failed ===`);
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error('ERROR:', e.message); process.exit(2); });
