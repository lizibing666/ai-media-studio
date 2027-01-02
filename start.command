#!/bin/bash
# AI Media Studio 一键启动：双击我就行，其余不用管。
# 出错时会停在窗口里显示原因，不会静默失败。
# 先把自己复制到临时文件再运行，这样 git 更新覆盖本文件时
# 不会把正在执行的脚本弄坏。
# 项目根目录定位：脚本可能被从 logs/backup-*/ 里的备份副本启动，
# 那时脚本所在目录不是项目根，必须向上找到真正的根目录，
# 否则会在备份目录里找配置、跑 git，必然失败。
_ams_find_root() {
  _d="$1"
  case "$_d" in
    */logs/backup-*) _d="${_d%/logs/backup-*}" ;;
  esac
  while [ -n "$_d" ] && [ "$_d" != "/" ]; do
    if [ -d "$_d/apps/api" ] && [ -f "$_d/docker-compose.yml" ]; then
      printf '%s\n' "$_d"
      return 0
    fi
    _d="$(dirname "$_d")"
  done
  printf '%s\n' "$1"
}
if [ -z "$AMS_START_TMP" ]; then
  _ams_script_dir="$(cd "$(dirname "$0")" && pwd)" || exit 1
  AMS_START_DIR="$(_ams_find_root "$_ams_script_dir")"
  export AMS_START_DIR
  _ams_tmp="$(mktemp "${TMPDIR:-/tmp}/ams-start.XXXXXX")" || exit 1
  cp "$0" "$_ams_tmp" || exit 1
  AMS_START_TMP="$_ams_tmp" exec bash "$_ams_tmp" "$@"
fi
# 继承来的 AMS_START_DIR 也可能指向备份目录，同样校正到项目根。
AMS_START_DIR="$(_ams_find_root "${AMS_START_DIR:-$PWD}")"
export AMS_START_DIR
cd "$AMS_START_DIR" || exit 1
mkdir -p logs

fail() {
  echo ""
  echo "启动失败：$1"
  echo "把这个窗口截图发给 Muse 就行。"
  read -r -p "按回车关闭窗口..." _
  exit 1
}

echo "== 拉取最新代码 =="
# 自愈拉取：本地被同步进来的未跟踪文件、或本地改动与远端冲突时，
# 先把改动备份到 logs/backup-<时间>/，再更新到 origin/main。
# .env、logs、storage 等被 gitignore 的用户数据不会被动；
# 与远端不冲突的未跟踪文件也保留原地。
if git rev-parse --git-dir >/dev/null 2>&1 && \
   git remote get-url origin >/dev/null 2>&1; then
  if git fetch --quiet origin main 2>>logs/git-fetch.log; then
    if [ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]; then
      _ts="$(date +%Y%m%d-%H%M%S)"
      _backup="logs/backup-$_ts"
      _remote_files="$(mktemp "${TMPDIR:-/tmp}/ams-remote.XXXXXX")"
      _conflicts="$(mktemp "${TMPDIR:-/tmp}/ams-conflicts.XXXXXX")"
      git ls-tree -r --name-only origin/main > "$_remote_files"
      git ls-files --others --exclude-standard | while IFS= read -r _f; do
        if grep -Fxq "$_f" "$_remote_files"; then
          echo "$_f" >> "$_conflicts"
        fi
      done
      _need_backup=0
      git diff --quiet HEAD -- || _need_backup=1
      [ -s "$_conflicts" ] && _need_backup=1
      if [ "$_need_backup" = 1 ]; then
        mkdir -p "$_backup"
        git status --porcelain > "$_backup/git-status.txt" 2>/dev/null || true
        git diff HEAD > "$_backup/tracked-changes.patch" 2>/dev/null || true
        git diff --name-only HEAD | while IFS= read -r _f; do
          if [ -f "$_f" ]; then
            mkdir -p "$_backup/$(dirname "$_f")"
            cp -p "$_f" "$_backup/$_f"
          fi
        done
        while IFS= read -r _f; do
          if [ -f "$_f" ]; then
            mkdir -p "$_backup/$(dirname "$_f")"
            cp -p "$_f" "$_backup/$_f"
          fi
        done < "$_conflicts"
        echo "本地改动已备份到 $_backup"
      fi
      # 冲突的未跟踪文件已备份，移走后才能合并；
      # 已跟踪文件的本地改动已备份，丢弃后才能快进。
      while IFS= read -r _f; do
        rm -f "$_f"
      done < "$_conflicts"
      git reset --hard HEAD >/dev/null 2>&1 || true
      if git merge --ff-only origin/main >>logs/git-pull.log 2>&1; then
        echo "代码已更新到最新"
      else
        # 本地提交与远端分叉：旧提交存到备份分支，再对齐远端。
        git branch "backup/start-$_ts" HEAD 2>/dev/null || true
        echo "本地与远端分叉，旧提交已存到分支 backup/start-$_ts"
        git reset --hard origin/main >>logs/git-pull.log 2>&1 || \
          echo "拉取失败，继续用本地代码启动"
      fi
      rm -f "$_remote_files" "$_conflicts"
    else
      echo "代码已是最新"
    fi
  else
    echo "拉取失败（可能没网），继续用本地代码启动"
  fi
fi
# 启动脚本本身被更新了就用新版重新跑一次（只重跑一次防循环）。
if [ -z "$AMS_START_UPDATED" ] && [ -f "$AMS_START_DIR/start.command" ] && \
   ! cmp -s "$AMS_START_DIR/start.command" "$AMS_START_TMP"; then
  echo "启动脚本已更新，用新版重新启动..."
  cd "$AMS_START_DIR" || exit 1
  AMS_START_UPDATED=1 AMS_START_TMP="" AMS_START_DIR="$AMS_START_DIR" \
    exec bash "$AMS_START_DIR/start.command" "$@"
fi

cd "$AMS_START_DIR" || exit 1
if [ ! -f .env ]; then
  echo "== 首次启动，生成本地配置 =="
  if [ -f .env.example ]; then
    cp .env.example .env || fail "生成本地配置失败"
  else
    # 配置模板缺失也不卡死：写一份默认配置（占位密钥），
    # 本地能先跑起来，真实密钥之后再填。
    echo "配置模板缺失，生成默认配置..."
    cat > .env <<'AMS_ENV_EOF' || fail "生成本地配置失败"
POSTGRES_USER=postgres
POSTGRES_PASSWORD=change-me
POSTGRES_DB=ai_media_studio
DATABASE_URL=postgresql+psycopg://postgres:change-me@127.0.0.1:5432/ai_media_studio
N8N_HOST=127.0.0.1
N8N_PORT=5678
N8N_PROTOCOL=http
N8N_ENCRYPTION_KEY=change-me-use-a-long-random-string
GENERIC_TIMEZONE=Asia/Shanghai
WEBHOOK_URL=http://127.0.0.1:5678/
WORKFLOW_LEASE_MODE_ENABLED=false
WORKFLOW_REAPER_ENABLED=false
WORKFLOW_LEASE_TTL_SECONDS=120
WORKFLOW_HEARTBEAT_INTERVAL_SECONDS=30
WORKFLOW_REAPER_INTERVAL_SECONDS=15
WORKFLOW_LEASE_MARGIN_SECONDS=10
WORKFLOW_EXECUTION_LIMIT_SECONDS=3600
API_PORT=8000
WEB_PORT=5173
VITE_API_BASE_URL=http://127.0.0.1:8000
AI_PROVIDER=placeholder
AI_API_BASE_URL=https://example.invalid/v1
AI_API_KEY=replace-with-local-secret
AI_MODEL=replace-with-model-name
AI_DEEPSEEK_THINKING=disabled
IMAGE_PROVIDER=placeholder
IMAGE_API_BASE_URL=https://example.invalid/v1
IMAGE_API_KEY=replace-with-local-secret
IMAGE_MODEL=replace-with-model-name
TTS_PROVIDER=placeholder
TTS_API_BASE_URL=https://example.invalid
TTS_API_KEY=replace-with-local-secret
TTS_MODEL=replace-with-model-name
TTS_SPEAKER=replace-with-speaker-id
AMS_ENV_EOF
  fi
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
echo "启动热点服务 DailyHotApi（首次需拉取镜像）..."
docker compose up -d dailyhot || echo "DailyHotApi 启动失败，热点扫描可先用微博源"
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
