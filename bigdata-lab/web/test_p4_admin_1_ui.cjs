// P4-Admin-1 前端权限 UI 测试（playwright-core + 本机 Chrome headless）
// 用法：node test_p4_admin_1_ui.cjs <stage>
//   stage=anon   未登录访问 /#/admin → 登录提示
//   stage=user   注册普通用户并登录后访问 /#/admin → 403 页
//   stage=admin  bash 已将该账号提升为 admin → 后台布局 + 侧边导航 + 5 页面
const { chromium } = require('playwright-core');
const fs = require('fs');

const BASE = 'http://127.0.0.1:18080';
const stage = process.argv[2] || 'anon';
const STATE_FILE = 'p4_admin_1_ui_state.json';
const results = [];
const ok = (name, cond, detail = '') => {
  results.push({ name, pass: !!cond, detail });
  console.log(`[${cond ? 'PASS' : 'FAIL'}] ${name}` + (cond ? '' : ` — ${detail}`));
};

(async () => {
  const browser = await chromium.launch({
    channel: 'chrome', headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage'],
  });
  const page = await (await browser.newContext()).newPage();
  page.setDefaultTimeout(30000);

  if (stage === 'anon') {
    await page.goto(`${BASE}/#/admin/overview`);
    await page.waitForSelector('.admin-card', { timeout: 15000 });
    const text = await page.textContent('.admin-card');
    ok('anon.login_required', /需要登录/.test(text), text.slice(0, 80));
    ok('anon.back_to_user_entry', await page.isVisible('text=前往普通用户端登录'));
  } else if (stage === 'user') {
    // 直接 API 注册（会话 Cookie 落在 page context 中）
    await page.goto(`${BASE}/#/`);
    const un = `p4admui${Date.now() % 1000000}`;
    const reg = await page.evaluate(async (un) => {
      const r = await fetch('/api/auth/register', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: un, password: 'adminui12345' }),
      });
      return { st: r.status, body: await r.json() };
    }, un);
    ok('user.register_ok', reg.st === 200, JSON.stringify(reg.body).slice(0, 100));
    fs.writeFileSync(STATE_FILE, JSON.stringify({ username: un }));

    await page.goto(`${BASE}/#/admin/overview`);
    await page.waitForSelector('.admin-card', { timeout: 15000 });
    const text = await page.textContent('.admin-card');
    ok('user.forbidden_page', /403/.test(text) && /无权限/.test(text), text.slice(0, 80));
    ok('user.back_entry_visible', await page.isVisible('text=返回普通用户端'));
  } else if (stage === 'admin') {
    const { username } = JSON.parse(fs.readFileSync(STATE_FILE, 'utf-8'));
    // 登录（已被 bash 提升为 admin）
    await page.goto(`${BASE}/#/`);
    await page.evaluate(async ({ username }) => {
      const r = await fetch('/api/auth/login', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password: 'adminui12345' }),
      });
      return r.status;
    }, { username });

    await page.goto(`${BASE}/#/admin/overview`);
    await page.waitForSelector('.admin-side', { timeout: 15000 });
    ok('admin.layout_sidebar', true);
    const navCount = await page.locator('.admin-nav-item').count();
    ok('admin.nav_5_items', navCount === 5, `count=${navCount}`);
    ok('admin.welcome_title', await page.isVisible('.admin-title'));

    // 5 个页面均可进入且显示标题 + 空态说明
    const pages = [
      ['/admin/overview', '管理总览'],
      ['/admin/data', '数据分析'],
      ['/admin/behavior', '用户行为分析'],
      ['/admin/models', '推荐模型分析'],
      ['/admin/system', '系统运行分析'],
    ];
    for (const [path, title] of pages) {
      await page.goto(`${BASE}/#${path}`);
      await page.waitForSelector('.admin-title', { timeout: 10000 });
      await page.waitForSelector('.admin-page', { timeout: 10000 });
      const t = await page.textContent('.admin-title');
      // P4-Admin-3：占位内容已由真实图表页面替换（不再断言「尚未开放」占位文案）
      const placeholderGone = !(await page.isVisible('text=本模块尚未开放'));
      ok(`admin.page_${title}`, t.trim() === title && placeholderGone,
         `title=${t.trim()} placeholderGone=${placeholderGone}`);
    }

    // 用户端不受影响：返回普通用户端正常（阶段 B 已改为统一用户端导航）
    await page.goto(`${BASE}/#/`);
    await page.waitForSelector('.user-shell .user-nav', { timeout: 15000 });
    const navLinks = await page.locator('.user-nav a').count();
    ok('admin.user_end_intact', navLinks >= 5, `nav_links=${navLinks}`);
  }

  fs.writeFileSync(`p4_admin_1_ui_${stage}_results.json`, JSON.stringify(results, null, 1));
  const fails = results.filter(r => !r.pass).length;
  console.log(`=== stage=${stage}: ${results.length - fails} passed / ${fails} failed ===`);
  await browser.close();
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('ERROR:', e.message); process.exit(2); });
