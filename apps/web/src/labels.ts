export const projectStatusLabel: Record<string, string> = {
  draft: "草稿",
  active: "进行中",
  archived: "已归档",
}

export const instanceStatusLabel: Record<string, string> = {
  draft: "未开始",
  running: "执行中",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
}

export const artifactStatusLabel: Record<string, string> = {
  draft: "草稿",
  submitted: "待审核",
  accepted: "已通过",
  rejected: "需修改",
}

export const assetKindLabel: Record<string, string> = {
  project_file: "项目文件",
  audio: "音频",
  video: "视频",
  cover: "封面",
  material: "素材",
}

export const assetStatusLabel: Record<string, string> = {
  active: "在用",
  archived: "已归档",
}

export const assetReviewLabel: Record<string, string> = {
  draft: "草稿",
  submitted: "待审核",
  accepted: "已通过",
  rejected: "需修改",
}

export const requirementStatusLabel: Record<string, string> = {
  missing: "待关联",
  linked: "已关联",
  submitted: "审核中",
  accepted: "已通过",
  rejected: "需修改",
}

export const imageGenerationStatusLabel: Record<string, string> = {
  queued: "排队中",
  running: "生成中",
  succeeded: "已生成",
  failed: "生成失败",
}

export const productionStatusLabel: Record<string, string> = {
  blocked: "阻塞",
  ready: "图片已齐",
  composing: "合成中",
  done: "成片完成",
  failed: "合成失败",
  cancelled: "已取消",
}

export const voiceGenerationStatusLabel: Record<string, string> = {
  missing: "未配音",
  queued: "排队中",
  running: "生成中",
  succeeded: "已配音",
  failed: "配音失败",
}

export function statusTone(status: string): "ok" | "warn" | "danger" | "info" | "neutral" {
  if (status === "active" || status === "succeeded" || status === "accepted" || status === "ready") return "ok"
  if (status === "running" || status === "submitted") return "info"
  if (status === "failed" || status === "rejected") return "danger"
  if (status === "archived" || status === "cancelled") return "neutral"
  return "warn"
}
