#!/bin/sh
# 每分钟 cron 看门: 8500 (TLS, 唯一公网入口) 不应答就整组重启
# (restart_service.sh 幂等, 先杀后起)。明文 8599 与第二入口 8501 都已
# 退役 (2026-11-17 内存定夺, 见 restart_service.sh 头注)。
# QTS 没有 systemd、crond 也不认 @reboot —— 开机自启全靠这一分钟节律:
# QTS 起机 (share 挂载完成后) crond 先跑, 第一次 tick 就把服务拉起来;
# 进程崩了最多断一分钟。
# data/watchdog.pause 存在时让路: 发版 sync.sh 正在整批换文件, 半棵树的
# 中间态不给看门狗起服务的机会 (dev-intermediate-state 缓存陷阱同款)。
# 2026-12-30: pause 加 15 分钟过期 —— sync.sh 正常几秒内清掉; 清理失败/
# 部署中断留下的陈旧 pause 会把看门狗永久哑火 (当日实锤: 服务崩后无人
# 拉起, 用户两次看到连接拒绝)。过期即作废, 看门狗接管。
BASE=$(cd "$(dirname "$0")/../.." && pwd) || exit 1   # 仓库根
LOG="$BASE/data/watchdog.log"

if [ -f "$BASE/data/watchdog.pause" ]; then
  # QTS busybox 没有 stat -c (旧判据的兜底 echo 0 会把新鲜 pause 当陈旧,
  # 看门狗在发版中途就接管 —— 2026-12-30 实锤), 换 find -mmin:
  [ -z "$(find "$BASE/data/watchdog.pause" -mmin +15 2>/dev/null)" ] && exit 0
  echo "$(date '+%F %T') 陈旧 pause (>15min) 作废, 看门狗恢复" >> "$LOG"
  rm -f "$BASE/data/watchdog.pause"
fi

# 两连击才判死: 迁移首日实测 8500 有 ~44 分钟一发的 ≥8s 短停摆, 单次抖动
# 不值得整组重启打断在放的流。第二击间隔 30s (2026-12-30: 机器降速时
# uvicorn 启动要 30-60s, 旧 5s 窗口会在启动途中杀自己 = 重启死循环实锤)。
_alive() {   # $1 = scheme $2 = port
  /sbin/curl -sk --max-time 8 -o /dev/null "$1://127.0.0.1:$2/"
}
_down() {
  if _alive "$1" "$2"; then return 1; fi
  sleep 30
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
