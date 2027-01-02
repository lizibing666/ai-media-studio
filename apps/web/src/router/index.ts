import { createRouter, createWebHistory } from "vue-router"
import ArtifactsView from "../views/ArtifactsView.vue"
import AssetsView from "../views/AssetsView.vue"
import DashboardView from "../views/DashboardView.vue"
import IdeasView from "../views/IdeasView.vue"
import ReviewsView from "../views/ReviewsView.vue"
import SettingsView from "../views/SettingsView.vue"
import ProductionsView from "../views/ProductionsView.vue"
import ShotsView from "../views/ShotsView.vue"
import WorkflowConsoleView from "../views/WorkflowConsoleView.vue"
import WorkflowListView from "../views/WorkflowListView.vue"
import OpsView from "../views/OpsView.vue"

export const routes = [
  { path: "/", redirect: "/ops" },
  { path: "/dashboard", name: "home", component: DashboardView, meta: { title: "工作台", section: "工作台" } },
  { path: "/ideas", name: "ideas", component: IdeasView, meta: { title: "选题中心", section: "选题中心" } },
  { path: "/workflows", name: "workflows", component: WorkflowListView, meta: { title: "工作流中心", section: "工作流中心" } },
  {
    path: "/workflows/:instanceId",
    name: "workflow-console",
    component: WorkflowConsoleView,
    meta: { title: "执行控制台", section: "工作流中心" },
  },
  { path: "/artifacts", name: "artifacts", component: ArtifactsView, meta: { title: "内容成果", section: "内容成果" } },
  { path: "/shots", name: "shots", component: ShotsView, meta: { title: "镜头管理", section: "镜头管理" } },
  { path: "/productions", name: "productions", component: ProductionsView, meta: { title: "视频生产", section: "视频生产" } },
  { path: "/reviews", name: "reviews", component: ReviewsView, meta: { title: "审核中心", section: "审核中心" } },
  { path: "/assets", name: "assets", component: AssetsView, meta: { title: "素材管理", section: "素材管理" } },
  { path: "/ops", name: "ops", component: OpsView, meta: { title: "运营驾驶舱", section: "运营" } },
  { path: "/settings", name: "settings", component: SettingsView, meta: { title: "系统设置", section: "系统设置" } },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior(to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    // 数据（双平台）菜单跳到驾驶舱的双平台数据区；数据区异步加载，稍等再滚。
    if (to.hash) return { el: to.hash, top: 80, behavior: "smooth" }
    return { top: 0 }
  },
})
