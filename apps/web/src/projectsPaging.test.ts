import { afterEach, describe, expect, it, vi } from "vitest"
import { listAllProjects, type Project } from "./api/resources"

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  })
}

function project(id: string): Project {
  return {
    id,
    workspace_id: "ws-1",
    slug: id,
    title: id,
    summary: null,
    status: "active",
    created_at: "2026-12-18T00:00:00Z",
    updated_at: "2026-12-18T00:00:00Z",
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe("listAllProjects", () => {
  it("returns the complete project set when pagination is stable", async () => {
    const first = Array.from({ length: 100 }, (_, index) => project(`project-${index + 1}`))
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://local.test")
      const page = url.searchParams.get("page") || "1"
      if (page === "2") {
        return json({ items: [project("project-101")], total: 101, page: 2, page_size: 100 })
      }
      return json({ items: first, total: 101, page: 1, page_size: 100 })
    }))
    const items = await listAllProjects()
    expect(items).toHaveLength(101)
    expect(new Set(items.map((item) => item.id)).size).toBe(101)
    expect(items[100]?.id).toBe("project-101")
  })

  it("rejects a later page that repeats a project id", async () => {
    const first = Array.from({ length: 100 }, (_, index) => project(`project-${index + 1}`))
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://local.test")
      const page = url.searchParams.get("page") || "1"
      if (page === "2") {
        return json({ items: [project("project-100"), project("project-101")], total: 101, page: 2, page_size: 100 })
      }
      return json({ items: first, total: 101, page: 1, page_size: 100 })
    }))
    await expect(listAllProjects()).rejects.toThrow("项目分页出现重复项目")
  })

  it("rejects pagination when total changes between pages", async () => {
    const first = Array.from({ length: 100 }, (_, index) => project(`project-${index + 1}`))
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
      const url = new URL(String(input), "http://local.test")
      const page = url.searchParams.get("page") || "1"
      if (page === "2") {
        return json({ items: [project("project-101")], total: 102, page: 2, page_size: 100 })
      }
      return json({ items: first, total: 101, page: 1, page_size: 100 })
    }))
    await expect(listAllProjects()).rejects.toThrow("项目总数在分页过程中发生变化")
  })
})
