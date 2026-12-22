# 更新记录

## 1.1.0（2026-12-22）

第一个公开版本。

- 采集服务改为通用：自动识别系统盘、第二块盘、网卡和 GPU 功耗上限，不再写死设备名。
- 数据目录改为 `~/.local/share/kirocrew-sysmon`，配置放在 `~/.config/kirocrew-sysmon.env`，服务名改为 `kirocrew-sysmon.service`。
- 新增 `install.sh`、`uninstall.sh`，一条命令安装、升级、卸载。
- 新增「任务记录」：`sysmon-run` 跑的每个任务永久记下用时、退出码和资源统计。
- 新增可选工具：EC2 实例存储临时盘、无头 Chrome GPU 检查。
- 告警阈值可以在配置文件里改。

## 1.0.0

内部版本：每秒刷新的资源曲线、24 小时历史、进程列表、渲染标记、告警。
