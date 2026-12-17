export const studioSnapshot = {
  source: "mock" as const,
  label: "模拟数据",
  notice: "这些数字和任务是界面样例，没有连接数据库或 API。",
  studioName: "AI自媒体工作室",
  studioNameEn: "AI Media Studio",
  systemStatus: "本地开发",
  statusDetail: "尚未接入数据库",
  projectCount: 3,
  pendingTaskCount: 2,
  recentTasks: [
    { id: "SAMPLE-01", title: "样例：核对选题资料", state: "待处理", time: "今天 09:30" },
    { id: "SAMPLE-02", title: "样例：整理口播提纲", state: "进行中", time: "今天 11:10" },
    { id: "SAMPLE-03", title: "样例：检查封面草稿", state: "待处理", time: "昨天 18:20" },
  ],
}
