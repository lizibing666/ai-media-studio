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
# 卡在迁移中的旧后端还没监听端口，按端口杀不掉；进程名也可能
# 是 python -m uvicorn / 绝对路径等变体，所以模式放宽并验证杀干净。
# 注意不要匹配到本脚本自己（start.command 不含这些模式）。
kill_stale() {
  pkill $1 -f "uvicorn" 2>/dev/null
  pkill $1 -f "app.main:app" 2>/dev/null
  pkill $1 -f "ai-media-studio/apps/api" 2>/dev/null
  pkill $1 -f "vite" 2>/dev/null
  for port in 8000 5173; do
    pids=$(lsof -ti tcp:$port 2>/dev/null)
    [ -n "$pids" ] && kill $1 $pids 2>/dev/null
  done
  return 0
}
kill_stale ""
sleep 2
kill_stale "-9"
sleep 1
if pgrep -f "uvicorn" >/dev/null 2>&1; then
  echo "警告：仍有 uvicorn 进程残留："
  pgrep -fl "uvicorn" || true
fi

echo "== 清理数据库旧连接（释放迁移锁）=="
# 旧后端即使进程没了，也可能在库里留下 idle in transaction 连接
# 占着表锁，新迁移建外键/建表时会一直等。启动前把本库所有
# 其他客户端连接全部终止（本地单用户，无其他正常使用者）。
psql_db() {
  docker compose exec -T postgres sh -c \
    'exec psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At' 
}
{
  echo "-- $(date) pg_stat_activity before cleanup --"
  psql_db <<'SQL' || true
SELECT pid || ' | ' || coalesce(state,'?') || ' | ' ||
       coalesce(wait_event_type,'') || '/' || coalesce(wait_event,'') ||
       ' | ' || left(coalesce(query,''), 120)
FROM pg_stat_activity
WHERE datname = current_database() AND pid <> pg_backend_pid();
SQL
} >> logs/db-connections.log 2>&1
psql_db <<'SQL' >/dev/null 2>&1 || true
SELECT pg_terminate_backend(pid)
FROM pg_stat_activity
WHERE datname = current_database()
  AND pid <> pg_backend_pid()
  AND backend_type = 'client backend';
SQL
sleep 2
remaining=$(psql_db <<'SQL' 2>/dev/null || echo "?"
SELECT count(*) FROM pg_stat_activity
WHERE datname = current_database()
  AND pid <> pg_backend_pid()
  AND backend_type = 'client backend';
SQL
)
echo "数据库旧连接剩余：${remaining:-?}"
if [ "$remaining" != "0" ]; then
  echo "仍有连接占着，重启数据库容器强制释放锁..."
  docker compose restart postgres || fail "数据库容器重启失败"
  for i in $(seq 1 30); do
    if docker compose exec -T postgres pg_isready -U postgres >/dev/null 2>&1; then
      break
    fi
    sleep 2
    [ "$i" = 30 ] && fail "数据库重启后 60 秒未就绪"
  done
  echo "数据库已重启，锁已释放"
fi

echo "== 启动后端（自动迁移）=="
cd apps/api || fail "找不到 apps/api"
if [ ! -d .venv ]; then
  python3 -m venv .venv || fail "创建 Python 虚拟环境失败"
fi
.venv/bin/pip install -q -e . || fail "后端依赖安装失败"
nohup .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 > ../../logs/api.log 2>&1 &
BACKEND_PID=$!
cd ../..

echo "等待后端就绪（首次迁移可能要一两分钟）..."
ok=0
for i in $(seq 1 90); do
  if curl -s -o /dev/null http://127.0.0.1:8000/api/v1/health; then
    ok=1; break
  fi
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo ""
    echo "后端进程已退出，日志最后 40 行："
    tail -40 logs/api.log
    fail "后端启动失败（见上方日志）"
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
