// P4-7 全系统集成验收：真实浏览器端到端测试（playwright-core + 本机 Chrome，headless）
// 覆盖任务书第三部分浏览器流程：注册/登录/刷新会话保持/三类搜索/详情/
// 评分/收藏/动态推荐与来源展示/登出/登出后拒绝/重新登录
const { chromium } = require('playwright-core');

const BASE = 'http://127.0.0.1:18080';
const UNAME = `p47ui${Date.now() % 1000000}`;
const results = [];
function ok(name, passed, detail = '') {
  results.push(!!passed);
  console.log((passed ? 'PASS ' : 'FAIL ') + name + (detail ? ' | ' + detail : ''));
}

(async () => {
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
  });
  const page = await browser.newPage();
  page.setDefaultTimeout(30000);

  // 1. 首页加载
  await page.goto(BASE);
  await page.waitForSelector('.tabs');
  ok('01.home_loaded', await page.locator('.tabs button').count() >= 3);

  // 2. 注册（自动登录）
  await page.locator('.tabs button', { hasText: '登录 / 注册' }).first().click();
  await page.locator('a', { hasText: '去注册' }).click();
  await page.locator('input[placeholder^="用户名"]').fill(UNAME);
  await page.locator('input[placeholder^="密码（至少"]').fill('p47ui123456');
  await page.locator('input[placeholder="确认密码"]').fill('p47ui123456');
  await page.locator('button[type=submit]').click();
  await page.waitForSelector('.userbox .uname');
  const unameShown = (await page.locator('.userbox .uname').textContent()).trim();
  ok('02.register_login_ok', unameShown === UNAME, unameShown);

  // 3. 刷新页面会话保持（P4-7 新增：HttpOnly Cookie + 服务端会话）
  await page.reload();
  await page.waitForSelector('.userbox .uname');
  const unameAfterReload = (await page.locator('.userbox .uname').textContent()).trim();
  ok('03.session_survives_reload', unameAfterReload === UNAME, unameAfterReload);

  // 4. 书名搜索
  await page.locator('.tabs button', { hasText: '书目检索与画像' }).click();
  await page.locator('input[placeholder^="按书名 / 作者 / ISBN"]').fill('Harry Potter');
  await page.locator('.card button.act', { hasText: '检索' }).first().click();
  await page.waitForFunction(
    () => /harry/i.test(document.querySelector('tbody tr td:nth-child(2)')?.textContent || ''),
    { timeout: 20000 });
  ok('04.search_by_title', true);

  // 5. 作者搜索
  await page.locator('input[placeholder^="按书名 / 作者 / ISBN"]').fill('Alice Sebold');
  await page.locator('.card button.act', { hasText: '检索' }).first().click();
  await page.waitForFunction(
    () => /sebold/i.test(document.querySelector('tbody tr td:nth-child(3)')?.textContent || ''),
    { timeout: 20000 });
  ok('05.search_by_author', true);

  // 6. ISBN 精确搜索
  await page.locator('input[placeholder^="按书名 / 作者 / ISBN"]').fill('043935806X');
  await page.locator('.card button.act', { hasText: '检索' }).first().click();
  await page.waitForFunction(
    () => /043935806X/i.test(document.querySelector('tbody tr td:nth-child(1)')?.textContent || ''),
    { timeout: 20000 });
  ok('06.search_by_isbn', true);

  // 7. 打开详情（ISBN 行）→ 提交评分 9 → 收藏 → 重新收藏幂等
  await page.locator('tbody tr').first().locator('button', { hasText: '画像' }).click();
  await page.waitForSelector('.card h2:has-text("图书画像")');
  await page.waitForSelector('select');
  await page.selectOption('select', '9');
  await page.locator('button', { hasText: '提交评分' }).click();
  await page.waitForSelector('.act-msg', { timeout: 15000 });
  const rateMsg = await page.locator('.act-msg').first().textContent();
  ok('07.rating_submitted', /评分已提交/.test(rateMsg || ''), rateMsg?.trim());

  await page.locator('button', { hasText: '收藏' }).first().click();
  await page.waitForSelector('.badge:has-text("已收藏")', { timeout: 15000 });
  ok('08.favorite_done', true);

  // 修改评分 9 → 3（前端即时反馈 + 徽标更新）
  await page.selectOption('select', '3');
  await page.locator('button', { hasText: '提交评分' }).click();
  await page.waitForSelector('.badge:has-text("当前有效评分 3")', { timeout: 15000 });
  ok('09.rating_modified', true, '评分徽标更新为 3');

  // 8. 我的动态推荐（等 Worker 生成批次；来源徽标如实展示）
  await page.locator('.tabs button', { hasText: '个性化推荐' }).click();
  await page.waitForSelector('h2:has-text("我的动态推荐（行为驱动")');
  let gotItems = false, srcBadges = [];
  for (let i = 0; i < 40; i++) {
    const n = await page.locator('.card:has(h2:has-text("我的动态推荐")) .rec-item').count();
    if (n >= 10) {
      gotItems = true;
      const sem = await page.locator('.badge', { hasText: '语义兴趣推荐' }).count();
      const fb = await page.locator('.badge', { hasText: '热门回退' }).count();
      srcBadges = [`semantic=${sem}`, `fallback=${fb}`];
      break;
    }
    await page.waitForTimeout(2000);
  }
  ok('10.dynamic_recs_with_source', gotItems, srcBadges.join(' '));

  // 9. 退出登录 → 行为区拒绝
  await page.locator('.userbox button', { hasText: '退出登录' }).click();
  await page.waitForSelector('.tabs button:has-text("登录 / 注册")');
  await page.locator('.tabs button', { hasText: '书目检索与画像' }).click();
  await page.locator('input[placeholder^="按书名 / 作者 / ISBN"]').fill('Harry');
  await page.locator('.card button.act', { hasText: '检索' }).first().click();
  await page.waitForSelector('.card .sub');
  const hint = await page.locator('text=登录后搜索行为将用于个性化推荐').count();
  ok('11.logout_blocks_behavior', hint >= 1, '登出后行为区隐藏/提示登录');

  // 10. 登出后刷新仍保持登出态（会话已吊销）
  await page.reload();
  await page.waitForSelector('.tabs');
  const authTabAgain = await page.locator('.tabs button', { hasText: '登录 / 注册' }).count();
  ok('12.logout_persists_after_reload', authTabAgain >= 1, '无残留会话');

  // 11. 重新登录成功（DB 会话闭环）
  await page.locator('.tabs button', { hasText: '登录 / 注册' }).first().click();
  await page.locator('input[placeholder^="用户名"]').fill(UNAME);
  await page.locator('input[placeholder^="密码（至少"]').fill('p47ui123456');
  await page.locator('button[type=submit]').click();
  await page.waitForSelector('.userbox .uname');
  const unameRelogin = (await page.locator('.userbox .uname').textContent()).trim();
  ok('13.relogin_ok', unameRelogin === UNAME, unameRelogin);

  await browser.close();
  const p = results.filter(Boolean).length;
  console.log(`\n== ${p} passed / ${results.length - p} failed ==`);

  const fs = require('fs');
  const path = require('path');
  const outDir = path.join(__dirname, 'results');
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(path.join(outDir, 'p4_7_ui_results.json'), JSON.stringify({
    suite: 'p4_7_ui_e2e', browser: 'chrome-headless', timestamp: new Date().toISOString(),
    test_user: UNAME, passed: p, failed: results.length - p, cases: results,
  }, null, 2));
  process.exit(results.every(Boolean) ? 0 : 1);
})().catch(e => { console.error('E2E ERROR:', e.message); process.exit(2); });
