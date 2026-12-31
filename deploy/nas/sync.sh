#!/bin/sh
# WSL → NAS 发版 (2026-11-17 迁移后 NAS 连不了 GitHub —— git 仓库走 bundle
# 是一条线, 应用代码走这条 rsync)。工作树直发: 和 WSL 时代「服务直读
# 工作树」同一模型, 未提交的批次改动也一并上 (静态文件现读盘立即生效,
# py 改动靠尾部的整组重启吃进去)。
# 永不覆盖 NAS 自留地:
#   data/     数据库 / 证书 / 日志 —— 割接那天从 WSL 整体迁来后归 NAS 管
#             (.acme.sh 续期路径也在里面, 割接时改写成 NAS 路径)
#   .env      NAS 版与 WSL 版分家: MYTESLA_MUSIC_DIR=/share/Media/Music,
#             HTTP_PORT=8599, TMDB_HOST=127.0.0.1
#   .venv     NAS 本机 uv 建的 CPython 3.13.9 (Public/python-env)
# 看门狗配合: 换文件前铺 data/watchdog.pause, 重启完才撤 —— 半棵树的
# 中间态不给看门狗起服务的机会 (中间态被车机吃住, ?v= 不变就永远坏)。
set -e
cd "$(dirname "$0")/../.." || exit 1   # 仓库根

NAS_DIR=/share/CACHEDEV1_DATA/Public/my-home

ssh nas "mkdir -p $NAS_DIR/data"   # 首跑兜底 (watchdog.pause 要落在里面)
# 发版自己的 pause 带同伴标记 (.ours), EXIT 只回收自己那只 —— 裸 trap
# 会把手工先落的 pause 一并删掉 (2026-12-31 实锤: 手工 pause 被吃, 看
# 门狗在预热窗口整组重启)。手工令牌已在位 (无 .ours) = 借它遮预热窗,
# 不新落不回收, 15 分钟自然过期
ssh nas "if [ ! -f $NAS_DIR/data/watchdog.pause ] || [ -f $NAS_DIR/data/watchdog.pause.ours ]; then touch $NAS_DIR/data/watchdog.pause $NAS_DIR/data/watchdog.pause.ours; fi"
trap 'ssh nas "if [ -f $NAS_DIR/data/watchdog.pause.ours ]; then rm -f $NAS_DIR/data/watchdog.pause $NAS_DIR/data/watchdog.pause.ours; fi"' EXIT

# 排除清单 = 开发机私有件不上 NAS (DB 旁产物 / IDE / 磁盘锚定件)。
# --delete: WSL 侧退役的文件在 NAS 也必须走 (静态现读盘, 半成品残留
# 会被吐出去); 排除项不带 --delete-excluded, NAS 自留地不动。
rsync -a --delete \
  --exclude .git/ --exclude .venv/ --exclude node_modules/ \
  --exclude __pycache__/ --exclude data/ --exclude .env \
  --exclude logs/ --exclude .pytest_cache/ --exclude .mypy_cache/ \
  --exclude .codeartsdoer/ --exclude androguard.db --exclude C: \
  --exclude .claude/ --exclude 'IMG_*.PNG' --exclude '*历史记录.txt' \
  --exclude 'music.db?mode=ro' \
  -e ssh ./ "nas:$NAS_DIR/"

ssh nas "$NAS_DIR/deploy/nas/restart_service.sh"
echo "发版完成: NAS 8500 TLS 已整组重启 (单口, 明文侧与第二入口已退役)"
