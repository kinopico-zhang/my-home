#!/bin/sh
# acme.sh 每日续期 (cron 04:17; 证书装在 data/certs/, 账户/续期状态在
# data/.acme.sh/, 2026-11-17 随 WSL→NAS 迁移整体搬来 —— conf 里
# Le_RealKeyPath / Le_RealFullChainPath / Le_ReloadCmd 的路径已改写成
# NAS 本机路径, DuckDNS token 在 account.conf 里自带, DNS-01 续期不依赖
# 服务本身在哪跑)。
# QTS cron 的 PATH 只有 /usr/bin:/bin, acme.sh 要用的 curl 在 /sbin、
# openssl 在 /opt/bin —— 这里补齐 PATH 再进 --cron。
# 续期成功后 Le_ReloadCmd 调 restart_service.sh 整组重启加载新证书。
export PATH=/sbin:/opt/bin:/usr/local/bin:/usr/bin:/bin
BASE=$(cd "$(dirname "$0")/../.." && pwd) || exit 1   # 仓库根
exec sh "$BASE/data/.acme.sh/acme.sh" --cron --home "$BASE/data/.acme.sh"
