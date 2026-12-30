// P4-Admin-1 管理员端路由（设计文档 admin_dashboard_information_architecture.md 方案 A）
// - hash 模式（/#/admin/...）：无需改动 nginx（SPA fallback 已就绪但 hash 最稳）；
// - 仅注册 /admin 子树，普通用户端 Tab 机制零迁移、完全不受影响；
// - 权限守卫仅作体验层（未登录引导去登录、非管理员显示 403 页），
//   真正的权限边界在后端 require_admin（每次请求实时查库）。
import { createRouter, createWebHashHistory } from 'vue-router';
import { auth, refreshAuth } from './store/auth.js';
import AdminLayout from './admin/AdminLayout.vue';
import AdminOverview from './admin/AdminOverview.vue';
import AdminData from './admin/AdminData.vue';
import AdminBehavior from './admin/AdminBehavior.vue';
import AdminModels from './admin/AdminModels.vue';
import AdminSystem from './admin/AdminSystem.vue';

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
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

export default router;
