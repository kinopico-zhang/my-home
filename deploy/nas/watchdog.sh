#!/bin/sh
# 每分钟 cron 看门: 8500 (TLS, 唯一公网入口) 不应答就整组重启
# (restart_service.sh 幂等, 先杀后起)。明文 8599 与第二入口 8501 都已
# 退役 (2026-11-17 内存定夺, 见 restart_service.sh 头注)。
# QTS 没有 systemd、crond 也不认 @reboot —— 开机自启全靠这一分钟节律:
# QTS 起机 (share 挂载完成后) crond 先跑, 第一次 tick 就把服务拉起来;
# 进程崩了最多断一分钟。
# data/watchdog.pause 存在时让路: 发版 sync.sh 正在整批换文件, 半棵树的
# 中间态不给看门狗起服务的机会 (dev-intermediate-state 缓存陷阱同款)。
BASE=$(cd "$(dirname "$0")/../.." && pwd) || exit 1   # 仓库根
LOG="$BASE/data/watchdog.log"

[ -f "$BASE/data/watchdog.pause" ] && exit 0

# 两连击才判死 (间隔 5s): 迁移首日实测 8500 有 ~44 分钟一发的 ≥8s 短停摆
# (探针在 data/probe.log 追根因), 单次抖动不值得整组重启打断在放的流。
_alive() {   # $1 = scheme $2 = port
  /sbin/curl -sk --max-time 8 -o /dev/null "$1://127.0.0.1:$2/"
}
_down() {
  if _alive "$1" "$2"; then return 1; fi
  sleep 5
  _alive "$1" "$2" && return 1 || return 0
}

for PORT in 8500; do
  if _down https "$PORT"; then
    echo "$(date '+%F %T') port $PORT 两连击不应答, 整组重启" >> "$LOG"
    "$BASE/deploy/nas/restart_service.sh"
    exit 0
  fi
done

# 日志只增不减, 超 2000 行砍掉前一半 (ddns.log 同款节律)
if [ -f "$LOG" ] && [ "$(wc -l < "$LOG")" -gt 2000 ]; then
  tail -n 1000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"
fi
