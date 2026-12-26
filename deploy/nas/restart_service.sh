#!/bin/sh
# NAS 本机重启 My Home 服务 (2026-11-17 服务从 WSL 迁回 NAS 本机跑)。
# 前身: WSL 时代是 systemctl --user my-home.service, 更早 NAS 一代是
# deploy/restart_service.sh (2026-10-12 退役) —— 本脚本是第三代接力棒,
# 结构沿用一代: QTS 没有 systemd 也没有 pkill (ps+grep+kill 找进程,
# 静默失败会端口冲突), setsid 脱终端后台跑。
# 端口单口: 8500 TLS 公网主入口 (路由器 8500 → NAS), 由 run.sh 起
# (.env 钉 HTTP_PORT=0 —— 明文侧与 8501 第二入口都已退役):
#   8599 明文  2026-11-17 内存定夺退役 (三实例把 8GB QTS 顶爆 → swap 卡死)
#   8501 TLS   2026-11-17 晚用户拍板再退役 —— 隧道时代 my-money 测试实例
#              换成的「完整应用第二入口」没有真实消费者: 路由器无转发,
#              与 8500 同 app 同数据, 单实例 1.15G RSS 在这台机器上
#              每一份都是稀缺品。要复活: 本文件 git 历史里抄回直起段 +
#              watchdog 加回 8501 巡检。
# 停摆根因留档 (同日实锤): 内存超卖 → Python 堆换出 swap → 换回的 D 状态
#   页故障抱 GIL 卡死事件循环 (探针抓到 kernel stack: swapin_readahead)。
#   swappiness 钉 10 (sysctl.conf 持久化, 这里开机兜底); QTS 默认 25 在
#   文件缓存重的机器上会优先换出应用堆 —— 换出=埋雷。
# 崩溃拉起/开机自启不归本脚本: watchdog.sh 每分钟 cron 兜 (QTS crond
# 不认 @reboot)。手动重启用它; acme.sh 续完证书的 Le_ReloadCmd 也是它。
# 日志 data/mytesla.log, 启动翻一代 .log.1 —— 流媒体请求日志一两天就
# 撑满 /tmp 那块 64MB 内存盘, 一路钉在 data/; TMPDIR/SQLITE_TMPDIR 钉
# data/service-tmp —— QTS 的 /tmp 连 Music Station 缓存都会来占 (2026-09-28
# 实报 database or disk is full)。
cd "$(dirname "$0")/../.." || exit 1   # 仓库根 (deploy/nas/ 上两级)

# 开机兜底 (幂等): crond 第一个 tick 就跑到这里
sysctl -w vm.swappiness=10 > /dev/null 2>&1

# 停旧: 全部 uvicorn 实例 + run.sh 壳。grep 模式里没有 restart_service
# 字样, ps 输出匹配不到本脚本自己; grep -v grep 挡掉管道里的 grep。
PIDS=$(ps | grep -E "uvicorn app\.main:app|sh \./run\.sh" | grep -v grep | awk '{print $1}')
[ -n "$PIDS" ] && kill $PIDS 2>/dev/null
# TERM 收不净 (流媒体长连接让优雅退出拖到分钟级 — 旧档 WSL 同款坑):
# 残留期间新旧两套并存 = 双份 1.15G, 8GB 机器上就是 swap 雷。8 秒宽限后强收。
sleep 8
PIDS=$(ps | grep -E "uvicorn app\.main:app|sh \./run\.sh" | grep -v grep | awk '{print $1}')
[ -n "$PIDS" ] && kill -9 $PIDS 2>/dev/null
sleep 1

# 日志翻代 (硬盘 9TB, 随便长)
[ -f data/mytesla.log.1 ] && rm -f data/mytesla.log.1
[ -f data/mytesla.log ] && mv data/mytesla.log data/mytesla.log.1

mkdir -p data/service-tmp
export TMPDIR="$PWD/data/service-tmp"
export SQLITE_TMPDIR="$PWD/data/service-tmp"

# 8500 TLS (run.sh: 读 .env, HTTP_PORT=0 不起明文侧)
# 看门狗闸自持: 启动含曲库全量装载 ~40-60s, 看门狗分不清「在启动」和
# 「死了」—— 11:22-11:23 实测撞出两连重启环 (52s 间隔)。起进程前铺
# watchdog.pause, 后台等端口真起来才撤 (带 $$ 令牌防撞后续重启的闸,
# 150s 超时兜底撤 —— 真起不来交还看门狗接手)。
echo $$ > data/watchdog.pause
setsid sh -c 'exec ./run.sh >> data/mytesla.log 2>&1' < /dev/null &
(
  i=0
  while [ $i -lt 50 ]; do
    /sbin/curl -sk -o /dev/null --max-time 3 https://127.0.0.1:8500/ && break
    sleep 3
    i=$((i + 1))
  done
  [ "$(cat data/watchdog.pause 2>/dev/null)" = "$$" ] && rm -f data/watchdog.pause
) &
