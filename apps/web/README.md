# Web

Vue 3、TypeScript 和 Vite。开发服务器只监听本机。

```bash
cd apps/web
npm install
npm test
npm run dev
```

打开 `http://127.0.0.1:5173/`。首页中的项目数、任务和状态都标记为模拟数据。

API 封装在 `src/api/client.ts`。默认请求 `http://127.0.0.1:8000`，可用 `VITE_API_BASE_URL` 覆盖。首页目前不调用它。
