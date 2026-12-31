#!/bin/bash
# AI Media Studio 一键启动：双击我就行，其余不用管。
set -e
cd "$(dirname "$0")"

echo "== 拉取最新代码 =="
git pull --ff-only || echo "拉取失败，继续用本地代码启动"

echo "== 启动数据库 =="
docker compose up -d postgres 2>/dev/null || docker-compose up -d postgres || echo "数据库启动跳过（可能已在运行）"

echo "== 启动后端（自动迁移）=="
cd apps/api
if [ ! -d .venv ]; then python3 -m venv .venv && .venv/bin/pip install -e . ; fi
(.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > /tmp/ai-media-api.log 2>&1 &)
cd ../..

echo "== 启动前端 =="
cd apps/web
[ -d node_modules ] || npm install
(npm run dev > /tmp/ai-media-web.log 2>&1 &)
cd ../..

sleep 5
open http://127.0.0.1:5173/
echo "已启动，浏览器打开 http://127.0.0.1:5173/ 即可使用。这个窗口可以关掉。"
