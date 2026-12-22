#!/usr/bin/env bash
# kirocrew-sysmon 安装脚本
#
#   bash install.sh                 安装采集服务 + 命令行工具（需要 sudo），再安装并启用 Kiro Crew 应用
#   bash install.sh --no-app        只装采集服务和命令行工具
#   bash install.sh --app-only      只装 / 更新 Kiro Crew 应用
#   bash install.sh --data DIR      数据目录（默认 ~/.local/share/kirocrew-sysmon）
#   bash install.sh --retain-hours N   曲线保留小时数（默认 24）
#   bash install.sh --scratch PATH  第二块要监控的盘的挂载点（默认 /mnt/render-scratch）
#
# 以要运行 Kiro Crew 的那个普通用户身份运行，不要用 sudo bash install.sh；脚本需要 root 的地方会自己调用 sudo。
# 必须在 Kiro Crew 之外的终端里运行（SSH / SSM / 本机终端），不要在 Kiro Crew 仪表板的内置终端里运行：
# 网关会拒绝来自沙箱的应用安装请求。
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DO_SERVICE=1; DO_APP=1
DATA_DIR="${HOME}/.local/share/kirocrew-sysmon"
RETAIN=24
SCRATCH=/mnt/render-scratch
while [ $# -gt 0 ]; do
  case "$1" in
    --no-app) DO_APP=0 ;;
    --app-only) DO_SERVICE=0 ;;
    --data) DATA_DIR="$2"; shift ;;
    --retain-hours) RETAIN="$2"; shift ;;
    --scratch) SCRATCH="$2"; shift ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "未知参数：$1（用 --help 看用法）"; exit 2 ;;
  esac
  shift
done

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[注意]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[错误]\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || die "请用普通用户运行（不要 sudo bash install.sh）。需要 root 的步骤脚本会自己调用 sudo。"
[ "$(uname -s)" = "Linux" ] || die "只支持 Linux（采集服务读 /proc 和 systemd）。"
[ -n "${KIROCREW_SANDBOX_LEVEL:-}" ] && warn "看起来是在 Kiro Crew 的沙箱终端里运行。应用安装那一步会被网关拒绝，请换 SSH / SSM 终端。"

USER_NAME="$(id -un)"; GROUP_NAME="$(id -gn)"
PY=""
for c in python3.12 python3.11 python3.10 python3.9 python3.8 python3; do
  p="$(command -v "$c" 2>/dev/null || true)"
  if [ -n "$p" ] && "$p" -c 'import sys,sqlite3; sys.exit(0 if sys.version_info >= (3,8) else 1)' 2>/dev/null; then PY="$p"; break; fi
done
[ -n "$PY" ] || die "找不到 Python 3.8 以上（带 sqlite3 模块）。"

if [ "$DO_SERVICE" = 1 ]; then
  command -v systemctl >/dev/null || die "没有 systemd，装不了常驻服务。可以用 --app-only 只装应用，再自己想办法常驻运行 collector/collector.py。"
  command -v nvidia-smi >/dev/null || warn "没找到 nvidia-smi：GPU 图会是空的，其它图正常。"

  PREFIX="${HOME}/.local/share/kirocrew-sysmon-bin"
  say "复制采集程序和命令行工具到 ${PREFIX}"
  mkdir -p "$PREFIX" "$DATA_DIR" "${HOME}/.config"
  install -m 0755 "$REPO/collector/collector.py" "$PREFIX/collector.py"
  install -m 0755 "$REPO/bin/sysmon-run" "$PREFIX/sysmon-run"
  install -m 0755 "$REPO/bin/sysmon-mark" "$PREFIX/sysmon-mark"

  ENVF="${HOME}/.config/kirocrew-sysmon.env"
  say "写配置 ${ENVF}"
  if [ -f "$ENVF" ]; then
    cp "$ENVF" "$ENVF.bak.$(date +%s)"
  fi
  cat > "$ENVF" <<EOF
# kirocrew-sysmon 配置。改完运行：sudo systemctl restart kirocrew-sysmon
SYSMON_DATA=${DATA_DIR}
SYSMON_RETAIN_HOURS=${RETAIN}
SYSMON_SCRATCH=${SCRATCH}
# SYSMON_IFACE=eth0
# SYSMON_ALERT_DISK_FREE_PCT=10
# SYSMON_ALERT_GPU_TEMP=80
# SYSMON_ALERT_MEM_FREE_PCT=5
EOF

  say "安装 systemd 服务 kirocrew-sysmon.service（需要 sudo）"
  UNIT=$(mktemp)
  cat > "$UNIT" <<EOF
[Unit]
Description=kirocrew-sysmon resource sampler (1 s)
After=network.target local-fs.target

[Service]
User=${USER_NAME}
Group=${GROUP_NAME}
EnvironmentFile=${ENVF}
ExecStart=${PY} ${PREFIX}/collector.py
Restart=always
RestartSec=3
Nice=10
IOSchedulingClass=idle
MemoryMax=300M

[Install]
WantedBy=multi-user.target
EOF
  sudo install -m 0644 "$UNIT" /etc/systemd/system/kirocrew-sysmon.service
  rm -f "$UNIT"
  sudo ln -sf "$PREFIX/sysmon-run" /usr/local/bin/sysmon-run
  sudo ln -sf "$PREFIX/sysmon-mark" /usr/local/bin/sysmon-mark
  sudo systemctl daemon-reload
  sudo systemctl enable kirocrew-sysmon.service >/dev/null
  sudo systemctl restart kirocrew-sysmon.service

  say "等第一批数据……"
  for _ in $(seq 1 10); do [ -s "$DATA_DIR/latest.json" ] && break; sleep 1; done
  if [ -s "$DATA_DIR/latest.json" ]; then
    echo "    采集服务正常：$(sudo journalctl -u kirocrew-sysmon -n 20 --no-pager -o cat 2>/dev/null | grep 'kirocrew-sysmon:' | tail -1)"
  else
    die "10 秒内没有数据。查看日志：sudo journalctl -u kirocrew-sysmon -n 50"
  fi
fi

if [ "$DO_APP" = 1 ]; then
  command -v kirocrew >/dev/null || die "找不到 kirocrew 命令。先装好 Kiro Crew，或者用 --no-app 只装采集服务。"
  if [ "$DATA_DIR" != "${HOME}/.local/share/kirocrew-sysmon" ] && [ ! -f "${HOME}/.config/kirocrew-sysmon.env" ]; then
    warn "自定义了数据目录但没有 ~/.config/kirocrew-sysmon.env，应用会找不到数据。"
  fi
  if kirocrew app list 2>/dev/null | awk '{print $1}' | grep -qx sysmon; then
    say "更新 Kiro Crew 应用 sysmon"
    kirocrew app update sysmon --source "$REPO/app"
  else
    say "安装 Kiro Crew 应用 sysmon"
    kirocrew app install "$REPO/app"
  fi
  kirocrew app enable sysmon
  echo
  say "完成。刷新 Kiro Crew 仪表板，侧边栏会出现「资源监控」。"
  echo "    如果应用页面或告警没有生效，运行一次：kirocrew restart"
fi

if [ "$DO_SERVICE" = 1 ]; then
  echo
  echo "常用命令："
  echo "  systemctl status kirocrew-sysmon          # 采集服务状态"
  echo "  sysmon-run \"任务名\" -- <命令>              # 跑长任务并记录资源"
  echo "  bash $REPO/uninstall.sh                   # 卸载"
fi
