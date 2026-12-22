#!/bin/bash
# 可选：把 EC2 实例存储（本地 NVMe，Instance Store）挂成临时盘 /mnt/render-scratch，开机自动挂载。
# 资源监控会自动把这块盘作为「第二块盘」显示读写速度、繁忙度和剩余空间，并在剩余空间不足时告警。
#
# ⚠ 实例存储在实例停止 / 休眠 / 终止后会被清空：只放能重新生成的东西（中间帧、编码缓存、TMPDIR），
#   源素材、成片、项目文件、备份都留在 EBS 上。
#
# 用法：sudo bash setup-render-scratch.sh [挂载点]      默认挂载点 /mnt/render-scratch
# 机器上有多块实例存储盘时用第一块；想用 RAID 0 合并多块请自己处理。
set -euo pipefail
MNT=${1:-/mnt/render-scratch}
OWNER=${SUDO_USER:-ec2-user}
[ "$(id -u)" -eq 0 ] || { echo "请用 sudo 运行"; exit 1; }

DEV=""
for d in /sys/block/nvme*n1; do
  [ -e "$d/device/model" ] || continue
  if [ "$(xargs < "$d/device/model")" = "Amazon EC2 NVMe Instance Storage" ]; then
    name=$(basename "$d")
    id=$(ls /dev/disk/by-id/ | grep -m1 "^nvme-Amazon_EC2_NVMe_Instance_Storage_.*" | while read -r l; do
           [ "$(readlink -f "/dev/disk/by-id/$l")" = "/dev/$name" ] && echo "$l" && break; done || true)
    DEV=${id:+/dev/disk/by-id/$id}; DEV=${DEV:-/dev/$name}
    break
  fi
done
[ -n "$DEV" ] || { echo "这台机器没有 EC2 实例存储盘（型号 Amazon EC2 NVMe Instance Storage），不需要这一步。"; exit 0; }
real=$(readlink -f "$DEV")
if findmnt -S "$real" >/dev/null; then echo "$real 已经挂载："; findmnt -S "$real"; exit 0; fi
echo "使用实例存储盘：$real（$DEV）→ $MNT"

HELPER=/usr/local/sbin/render-scratch-mount
cat > "$HELPER" <<EOF
#!/bin/bash
set -euo pipefail
DEV=$DEV
MNT=$MNT
model=\$(xargs < "/sys/block/\$(basename "\$(readlink -f "\$DEV")")/device/model")
[ "\$model" = "Amazon EC2 NVMe Instance Storage" ] || { echo "\$DEV 不是实例存储，拒绝格式化"; exit 1; }
blkid "\$DEV" >/dev/null 2>&1 || /usr/sbin/mkfs.xfs -f -L render-tmp "\$DEV"
mkdir -p "\$MNT"
findmnt "\$MNT" >/dev/null || mount -o noatime "\$DEV" "\$MNT"
chown $OWNER: "\$MNT"; chmod 0755 "\$MNT"
printf '这是 EC2 实例存储，只当临时盘用。实例停止、休眠或终止后这里的文件全部清空。\n不要放源素材、成片或任何需要保留的数据。\n' > "\$MNT/README-临时盘.txt"
EOF
chmod 0755 "$HELPER"
cat > /etc/systemd/system/render-scratch.service <<EOF
[Unit]
Description=Mount EC2 instance store as scratch ($MNT)
After=local-fs.target
Before=kirocrew-sysmon.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$HELPER
ExecStop=/bin/umount $MNT

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now render-scratch.service
df -h "$MNT"
