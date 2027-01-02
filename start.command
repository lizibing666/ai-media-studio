#!/bin/bash
# AI Media Studio 一键启动：双击我就行，其余不用管。
# 出错时会停在窗口里显示原因，不会静默失败。
cd "$(dirname "$0")" || exit 1
mkdir -p logs

fail() {
  echo ""
  echo "启动失败：$1"
  echo "把这个窗口截图发给 Muse 就行。"
  read -r -p "按回车关闭窗口..." _
  exit 1
}

echo "== 拉取最新代码 =="
git pull --ff-only || echo "拉取失败，继续用本地代码启动"

if [ ! -f .env ]; then
  echo "== 首次启动，生成本地配置 =="
  cp .env.example .env || fail "生成本地配置失败"
fi

echo "== 启动数据库 =="
if ! docker info >/dev/null 2>&1; then
  echo "Docker 没在运行，正在打开 Docker Desktop..."
  open -a Docker || fail "打不开 Docker Desktop，请确认已安装"
  for i in $(seq 1 60); do
    docker info >/dev/null 2>&1 && break
    sleep 2
    [ "$i" = 60 ] && fail "Docker Desktop 启动超时"
  done
fi
docker compose up -d postgres || fail "数据库容器启动失败"
echo "等待数据库就绪..."
for i in $(seq 1 30); do
  if docker compose exec -T postgres pg_isready -U postgres >/dev/null 2>&1; then
    break
  fi
  sleep 2
  [ "$i" = 30 ] && fail "数据库 60 秒内未就绪"
done

echo "== 清理旧进程 =="
# 按进程名杀：卡在迁移中的旧后端还没监听端口，按端口杀不掉，
# 它会占着数据库锁让新后端一直等。
pkill -f "uvicorn app.main:app" 2>/dev/null
pkill -f "vite" 2>/dev/null
for port in 8000 5173; do
  pids=$(lsof -ti tcp:$port 2>/dev/null)
  [ -n "$pids" ] && kill $pids 2>/dev/null
done
sleep 2
pkill -9 -f "uvicorn app.main:app" 2>/dev/null
sleep 1

echo "== 启动后端（自动迁移）=="
cd apps/api || fail "找不到 apps/api"
if [ ! -d .venv ]; then
  python3 -m venv .venv || fail "创建 Python 虚拟环境失败"
fi
.venv/bin/pip install -q -e . || fail "后端依赖安装失败"
nohup .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > ../../logs/api.log 2>&1 &
cd ../..

echo "等待后端就绪（首次迁移可能要一两分钟）..."
ok=0
for i in $(seq 1 90); do
  if curl -s -o /dev/null http://127.0.0.1:8000/api/v1/health; then
    ok=1; break
  fi
  printf "."
  sleep 2
done
echo ""
if [ "$ok" != 1 ]; then
  echo "后端日志最后 30 行："
  tail -30 logs/api.log
  fail "后端 180 秒内未就绪"
fi
echo "后端已就绪 http://127.0.0.1:8000"

echo "== 启动前端 =="
cd apps/web || fail "找不到 apps/web"
[ -d node_modules ] || npm install || fail "前端依赖安装失败"
nohup npm run dev > ../../logs/web.log 2>&1 &
cd ../..

for i in $(seq 1 30); do
  curl -s -o /dev/null http://127.0.0.1:5173/ && break
  sleep 1
done
open http://127.0.0.1:5173/
echo "已启动，浏览器打开 http://127.0.0.1:5173/ 即可使用。这个窗口可以关掉。"
