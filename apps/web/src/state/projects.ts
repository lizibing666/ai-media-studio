import { ref } from "vue"
import { ApiError } from "../api/client"
import { getProject, listProjects, type Project } from "../api/resources"

const projects = ref<Project[]>([])
const projectTotal = ref(0)
const projectId = ref(sessionStorage.getItem("ams.projectId") || "")
const projectsError = ref("")
const projectsLoading = ref(false)
let pending: Promise<void> | null = null

export function resetProjectSelection() {
  projects.value = []
  projectTotal.value = 0
  projectId.value = ""
  projectsError.value = ""
  projectsLoading.value = false
  pending = null
  sessionStorage.removeItem("ams.projectId")
}

export function useProjects() {
  function choose(id: string) {
    projectId.value = id
    sessionStorage.setItem("ams.projectId", id)
  }

  async function ensure() {
    if (pending) return pending
    const run = async () => {
      projectsLoading.value = true
      projectsError.value = ""
      try {
        const page = await listProjects(1, 100)
        projects.value = page.items
        projectTotal.value = page.total
        if (projectId.value && !page.items.some((item) => item.id === projectId.value)) {
          try {
            const current = await getProject(projectId.value)
            if (current.id !== projectId.value) throw new Error("project_mismatch")
            projects.value = [current, ...page.items.filter((item) => item.id !== current.id)]
          } catch {
            choose(page.items[0]?.id || "")
          }
        } else if (!page.items.some((item) => item.id === projectId.value)) {
          choose(page.items[0]?.id || "")
        }
      } catch (caught) {
        projects.value = []
        projectTotal.value = 0
        projectId.value = ""
        sessionStorage.removeItem("ams.projectId")
        projectsError.value = caught instanceof ApiError ? caught.message : "网络异常，项目列表已清空。"
        throw caught
      } finally {
        projectsLoading.value = false
      }
    }
    pending = run().finally(() => {
      pending = null
    })
    return pending
  }

  return { projects, projectTotal, projectId, projectsError, projectsLoading, choose, ensure }
}
