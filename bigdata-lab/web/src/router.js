// 路由（Hash 模式 /#/...）
// - 阶段 B：普通用户端统一布局 UserLayout + 页面路由（首页 / 图书库 / 图书详情 / 智能预测 /
//   为我推荐 / 我的书架 / 个人中心 / 兴趣引导 / 登录注册）；
// - 管理员 /admin/* 仍由独立布局 AdminLayout 接管，路由与权限逻辑完全保持不变；
// - 权限边界在后端（require_admin 每次请求实时查库），前端仅做体验层分流。
import { createRouter, createWebHashHistory } from 'vue-router';
import AdminLayout from './admin/AdminLayout.vue';
import AdminOverview from './admin/AdminOverview.vue';
import AdminData from './admin/AdminData.vue';
import AdminBehavior from './admin/AdminBehavior.vue';
import AdminModels from './admin/AdminModels.vue';
import AdminSystem from './admin/AdminSystem.vue';
import UserLayout from './user/UserLayout.vue';
import HomeView from './user/HomeView.vue';
import LibraryView from './user/LibraryView.vue';
import BookDetailView from './user/BookDetailView.vue';
import ProfileView from './user/ProfileView.vue';
import LoginView from './user/LoginView.vue';
import StageShell from './user/StageShell.vue';

const router = createRouter({
  history: createWebHashHistory(),
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition;
    return { top: 0 };
  },
  routes: [
    // ---------------------------------------------------------------- 普通用户端
    {
      path: '/',
      component: UserLayout,
      children: [
        { path: '', name: 'home', component: HomeView, meta: { title: '首页' } },
        { path: 'library', name: 'library', component: LibraryView, meta: { title: '图书库' } },
        { path: 'books/:isbn', name: 'book-detail', component: BookDetailView, meta: { title: '图书详情' } },
        { path: 'predict', redirect: '/predict/reputation' },
        {
          path: 'predict/reputation', name: 'predict-reputation', component: StageShell,
          meta: { title: '图书口碑预测' },
          props: {
            title: '智能预测 · 图书口碑预测',
            eyebrow: '阶段 B · 框架页（阶段 E 交付）',
            summary: '预测一本图书可能具有的整体评分水平（图书整体层面，不代表当前登录用户的个人评分）。',
            apiHint: '当前无正式在线推理 API（阶段 A 缺口 G4）',
            planned: [
              '选择平台已有图书，读取真实书目信息',
              '新书信息录入（仅用于本次预测的临时输入，不自动写入正式图书库）',
              '调用正式模型推理接口（需先完成模型治理与在线推理 API）',
              '展示预测评分、模型版本、预测时间与适用性说明',
            ],
            boundary: '阶段 A 已核实：t_model_registry 中 book_quality.* 模型 online_usable=0，仓库仅有离线模型与离线预测结果；/api/predict/baseline 只是规则基线排序。本页不会用规则排序、随机数或静态数组冒充模型预测。',
          },
        },
        {
          path: 'predict/personal', name: 'predict-personal', component: StageShell,
          meta: { title: '我的评分预测' },
          props: {
            title: '智能预测 · 我的个人评分预测',
            eyebrow: '阶段 B · 框架页（阶段 E 交付）',
            summary: '预测当前登录用户可能给某本图书打多少分，并在用户提交真实评分后展示对比。',
            apiHint: '当前无在线预测 API，平台用户不在 NCF 模型域内（阶段 A 缺口 G5）',
            planned: [
              '选择图书并读取当前登录用户身份（platform_user_id，来自会话）',
              '检查模型是否支持该用户与目标图书（冷启动 / 域外 / 交互不足如实说明）',
              '调用真实预测接口，展示预测分数、模型名称/版本、预测时间',
              '用户提交真实评分后展示预测误差（仅真实评分存在时计算）',
            ],
            boundary: '阶段 A 已核实：rating.ncf_neumf 仅使用 Book-Crossing user_id / book_id 映射训练，online_usable=0；平台注册用户不在模型域内，且禁止将平台用户 ID 与 BX 用户 ID 混用。本页不会把热门均分或 BX 历史用户评分伪装成你的个人预测。',
          },
        },
        {
          path: 'recommend', name: 'recommend', component: StageShell,
          meta: { title: '为我推荐' },
          props: {
            title: '为我推荐',
            eyebrow: '阶段 B · 框架页（阶段 D 交付）',
            summary: '展示由你的真实行为驱动生成的个性化推荐，并如实标注推荐来源与理由。',
            apiHint: 'GET /api/me/recommendations · GET /api/recommendations/batches/{batch_id} · GET /api/recommendation-tasks/{request_id} · POST /api/events',
            planned: [
              '推荐图书卡片（排版封面、书名、作者）与推荐理由',
              '来源徽标：语义兴趣推荐（个性化） / 热门回退（非个性化，如实标注）',
              '推荐批次、模型名称与版本；生成时间（接口有提供时）',
              '卡片内查看详情、收藏、评分与「感兴趣」点击记录',
              '空态引导与推荐任务状态轮询（pending / processing / merged / success / failed）',
              '不提供「不感兴趣」反馈（后端无对应事件类型，阶段 A 缺口 G7）',
            ],
            boundary: '阶段 B 仅完成路由与页面框架；首页已用真实 /api/me/recommendations 接口展示推荐摘要。完整推荐列表与交互在阶段 D 接入，不重新实现算法，不以热门回退冒充个性化语义推荐。',
          },
        },
        {
          path: 'my-books', name: 'my-books', component: StageShell,
          meta: { title: '我的书架' },
          props: {
            title: '我的书架',
            eyebrow: '阶段 B · 框架页（阶段 E 交付）',
            summary: '集中展示当前登录用户的真实图书活动：我的评分、我的收藏、最近浏览、评分预测与我的兴趣。',
            apiHint: '现有：GET /api/me/interest · GET /api/me/book-state/{bx_book_id}；缺口：列表接口（G2）与预测历史（G6）',
            planned: [
              '我的评分：真实评分与最近状态变更时间（修改评分复用 rating 事件）',
              '我的收藏：已收藏图书，取消收藏复用 unfavorite 事件',
              '最近浏览：待后端提供浏览历史列表接口（G2）',
              '我的评分预测：待在线预测与预测历史持久化（G5 / G6）',
              '我的兴趣：真实行为计数器与最近搜索（GET /api/me/interest 可读取）',
            ],
            boundary: '阶段 A 已核实：后端目前只有单本状态查询，没有「我的评分 / 我的收藏 / 最近浏览」列表接口（G2），删除评分也无接口；本页不展示任何模拟数据或本地伪造的浏览/收藏记录。',
          },
        },
        { path: 'profile', name: 'profile', component: ProfileView, meta: { title: '个人中心' } },
        {
          path: 'onboarding', name: 'onboarding', component: StageShell,
          meta: { title: '兴趣引导' },
          props: {
            title: '首次兴趣引导',
            eyebrow: '阶段 B · 框架页（阶段 D 交付，依赖 G1）',
            summary: '分三步选择喜欢的图书类型、感兴趣的主题或作者、代表性图书，帮助系统了解你的初始阅读偏好。',
            apiHint: '待后端提供初始偏好持久化接口（阶段 A 缺口 G1）',
            planned: [
              '第一步：选择喜欢的图书类型',
              '第二步：选择感兴趣的主题、作者或图书',
              '第三步：选择若干本代表性图书或初始偏好反馈',
              '进度展示、上一步 / 下一步、允许跳过；已完成用户不重复强制引导',
            ],
            boundary: '阶段 A 已核实：现有行为事件接口不接受偏好设置类型，数据库也无偏好存储字段 / 表（G1）。在 G1 方案确认前，本页不使用 localStorage 冒充持久化，也不把偏好选择伪装成真实评分或收藏。',
          },
        },
      ],
    },

    // ---------------------------------------------------------------- 登录 / 注册
    { path: '/login', name: 'login', component: LoginView, meta: { title: '登录', authMode: 'login' } },
    { path: '/register', name: 'register', component: LoginView, meta: { title: '注册', authMode: 'register' } },

    // ---------------------------------------------------------------- 管理员后台（保持不变）
    {
      path: '/admin',
      component: AdminLayout,
      children: [
        { path: '', redirect: '/admin/overview' },
        { path: 'overview', name: 'admin-overview', component: AdminOverview,
          meta: { title: '管理总览' } },
        { path: 'data', name: 'admin-data', component: AdminData,
          meta: { title: '数据分析' } },
        { path: 'behavior', name: 'admin-behavior', component: AdminBehavior,
          meta: { title: '用户行为分析' } },
        { path: 'models', name: 'admin-models', component: AdminModels,
          meta: { title: '推荐模型分析' } },
        { path: 'system', name: 'admin-system', component: AdminSystem,
          meta: { title: '系统运行分析' } },
      ],
    },
  ],
});

router.afterEach((to) => {
  const t = to.meta?.title;
  document.title = t ? `${t} · BookWise` : 'BookWise · 开放图书评分预测与个性化推荐系统';
});

export default router;
