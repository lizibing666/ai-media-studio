import { createRouter, createWebHistory } from "vue-router"
import HomeView from "../views/HomeView.vue"
import WorkflowConsoleView from "../views/WorkflowConsoleView.vue"
import WorkflowListView from "../views/WorkflowListView.vue"

export const routes = [
  { path: "/", name: "home", component: HomeView },
  { path: "/workflows", name: "workflows", component: WorkflowListView },
  { path: "/workflows/:instanceId", name: "workflow-console", component: WorkflowConsoleView },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})
