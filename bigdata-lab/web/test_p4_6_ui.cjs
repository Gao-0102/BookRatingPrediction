// P4-6 浏览器端端到端验证（playwright-core + 本机 Chrome，headless）
// 覆盖：注册/登录 UI、图书搜索、详情页评分/收藏、我的动态推荐、登出拒绝
const { chromium } = require('playwright-core');

const BASE = 'http://127.0.0.1:18080';
const UNAME = `p46ui${Date.now() % 1000000}`;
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

  // 1. 首页加载，未登录显示「登录 / 注册」入口
  await page.goto(BASE);
  await page.waitForSelector('.tabs');
  const authTab = await page.locator('.tabs button', { hasText: '登录 / 注册' }).count();
  ok('01.home_shows_auth_tab', authTab >= 1, `count=${authTab}`);

  // 2. 注册（UI 表单 + 输入校验）
  await page.locator('.tabs button', { hasText: '登录 / 注册' }).first().click();
  await page.locator('a', { hasText: '去注册' }).click();
  await page.locator('input[placeholder^="用户名"]').fill(UNAME);
  await page.locator('input[placeholder^="密码（至少"]').fill('uitest123456');
  await page.locator('input[placeholder="确认密码"]').fill('uitest1234567'); // 故意不一致
  await page.locator('button[type=submit]').click();
  const errShown = await page.locator('.err', { hasText: '两次输入的密码不一致' }).count();
  ok('02.register_client_validation', errShown === 1, '前端校验拦截不一致密码');

  // 3. 正确填写并注册成功（自动登录，topbar 出现用户名与退出按钮）
  await page.locator('input[placeholder="确认密码"]').fill('uitest123456');
  await page.locator('button[type=submit]').click();
  await page.waitForSelector('.userbox .uname');
  const unameShown = await page.locator('.userbox .uname').textContent();
  ok('03.register_login_ok', unameShown && unameShown.trim() === UNAME, unameShown.trim());

  // 4. 图书搜索（输入 Harry 检索，结果应为 Harry 相关；等行为徽标出现=新结果已返回）
  await page.locator('.tabs button', { hasText: '书目检索与画像' }).click();
  await page.locator('input[placeholder^="按书名 / 作者 / ISBN"]').fill('Harry Potter');
  await page.locator('.card button.act', { hasText: '检索' }).first().click();
  await page.waitForSelector('.badge:has-text("搜索行为已记录")', { timeout: 20000 });
  // 等待表格首行真正变为 Harry（规避 DOM 更新与徽标插入的时序差）
  let searchTitle = '';
  try {
    await page.waitForFunction(
      () => /harry/i.test(document.querySelector('tbody tr td:nth-child(2)')?.textContent || ''),
      { timeout: 20000 });
  } catch {}
  searchTitle = await page.locator('tbody tr td:nth-child(2)').first().textContent();
  ok('04.search_filtered', /Harry/i.test(searchTitle || ''), searchTitle?.trim().slice(0, 40));
  ok('04b.search_event_recorded', true, 'search 行为事件已提交');

  // 5. 打开图书详情 → view 事件；提交评分 9；收藏；重复收藏幂等提示
  await page.locator('tbody tr').first().locator('button', { hasText: '画像' }).click();
  await page.waitForSelector('.card h2:has-text("图书画像")');
  await page.waitForSelector('select'); // 行为区出现（登录态）
  await page.selectOption('select', '9');
  await page.locator('button', { hasText: '提交评分' }).click();
  await page.waitForSelector('.act-msg', { timeout: 15000 });
  const rateMsg = await page.locator('.act-msg').first().textContent();
  ok('05.rating_submitted', /评分已提交/.test(rateMsg || ''), rateMsg?.trim());
  const favBtn = page.locator('button', { hasText: '收藏' }).first();
  await favBtn.click();
  await page.waitForSelector('.act-msg:has-text("已收藏")', { timeout: 15000 });
  ok('06.favorite_done', true);
  await page.waitForSelector('.badge:has-text("已收藏")', { timeout: 15000 });
  const favBadge = await page.locator('.badge', { hasText: '已收藏' }).count();
  const curRatingBadge = await page.locator('.badge', { hasText: '当前有效评分 9' }).count();
  ok('06b.state_from_backend', favBadge >= 1 && curRatingBadge >= 1,
     `fav=${favBadge} rating9=${curRatingBadge}`);
  // 6b2. 重复收藏幂等（再次点击「取消收藏」→「收藏」，或直接再点收藏观察状态不重复累计）
  await page.locator('button', { hasText: '取消收藏' }).first().click();
  await page.waitForSelector('.act-msg:has-text("已取消收藏")', { timeout: 15000 });
  await page.locator('button', { hasText: /^收藏$/ }).first().click();
  await page.waitForSelector('.badge:has-text("已收藏")', { timeout: 15000 });
  ok('06c.refavorite_ok', true, '取消后重新收藏状态正确');

  // 6. 我的动态推荐（等待 Worker 生成批次）
  await page.locator('.tabs button', { hasText: '个性化推荐' }).click();
  await page.waitForSelector('h2:has-text("我的动态推荐（行为驱动")');
  // 轮询等待推荐条目出现（最多 60s）
  let gotItems = false, codeBadge = '';
  for (let i = 0; i < 30; i++) {
    const n = await page.locator('.card:has(h2:has-text("我的动态推荐")) .rec-item').count();
    if (n >= 10) {
      gotItems = true;
      codeBadge = (await page.locator('.badge', { hasText: '语义兴趣推荐' }).first()
        .textContent().catch(() => '')) || '';
      break;
    }
    await page.waitForTimeout(2000);
  }
  ok('07.dynamic_recs_shown', gotItems, `语义徽标=${codeBadge.trim()}`);

  // 7. 退出登录 → 受保护行为拒绝（详情页显示登录提示）
  await page.locator('.userbox button', { hasText: '退出登录' }).click();
  await page.waitForSelector('.tabs button:has-text("登录 / 注册")');
  await page.locator('.tabs button', { hasText: '书目检索与画像' }).click();
  await page.locator('input[placeholder^="按书名 / 作者 / ISBN"]').fill('Harry');
  await page.locator('.card button.act', { hasText: '检索' }).first().click();
  await page.waitForSelector('.card .sub');
  const hint = await page.locator('text=登录后搜索行为将用于个性化推荐').count();
  ok('08.logout_blocks_behavior', hint >= 1, '登出后行为区隐藏/提示登录');

  await browser.close();
  const p = results.filter(Boolean).length;
  console.log(`\n== ${p} passed / ${results.length - p} failed ==`);
  process.exit(results.every(Boolean) ? 0 : 1);
})().catch(e => { console.error('E2E ERROR:', e.message); process.exit(2); });
