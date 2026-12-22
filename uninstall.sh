#!/usr/bin/env bash
# kirocrew-sysmon 卸载脚本
#   bash uninstall.sh              停用并删除采集服务、命令行工具、Kiro Crew 应用；保留数据目录
#   bash uninstall.sh --purge      连数据目录和配置文件一起删除
# 在 Kiro Crew 之外的终端里，用普通用户运行。
set -uo pipefail
PURGE=0; [ "${1:-}" = "--purge" ] && PURGE=1
ENVF="${HOME}/.config/kirocrew-sysmon.env"
DATA_DIR="${HOME}/.local/share/kirocrew-sysmon"
if [ -f "$ENVF" ]; then
  v=$(grep -E '^SYSMON_DATA=' "$ENVF" | tail -1 | cut -d= -f2-); [ -n "$v" ] && DATA_DIR="$v"
fi

if command -v kirocrew >/dev/null && kirocrew app list 2>/dev/null | awk '{print $1}' | grep -qx sysmon; then
  echo "==> 卸载 Kiro Crew 应用 sysmon"
  kirocrew app disable sysmon || true
  kirocrew app uninstall sysmon || true
fi

if [ -f /etc/systemd/system/kirocrew-sysmon.service ]; then
  echo "==> 停用并删除 kirocrew-sysmon.service（需要 sudo）"
  sudo systemctl disable --now kirocrew-sysmon.service || true
  sudo rm -f /etc/systemd/system/kirocrew-sysmon.service
  sudo systemctl daemon-reload
fi
for f in /usr/local/bin/sysmon-run /usr/local/bin/sysmon-mark; do
  [ -L "$f" ] && sudo rm -f "$f"
done
rm -rf "${HOME}/.local/share/kirocrew-sysmon-bin"

if [ "$PURGE" = 1 ]; then
  echo "==> 删除数据目录 ${DATA_DIR} 和配置 ${ENVF}"
  rm -rf "$DATA_DIR"; rm -f "$ENVF"
else
  echo "==> 保留了数据目录 ${DATA_DIR}（任务记录在 renders.jsonl）。要一起删除：bash uninstall.sh --purge"
fi
echo "完成。"
