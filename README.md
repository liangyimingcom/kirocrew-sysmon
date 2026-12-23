# kirocrew-sysmon · 资源监控

给 [Kiro Crew](https://github.com/kirodotdev/KiroCrew) 用的本机资源监控应用。装好后侧边栏多一个「资源监控」，点开就能看到这台机器的 CPU、内存、磁盘、网络和 NVIDIA GPU 曲线，每秒刷新，能回看历史。

最适合在云主机上跑渲染、编码、AI 推理这类长任务的人：一眼看出 GPU 到底有没有用上、瓶颈在 CPU 还是磁盘、临时盘还剩多少空间。

## 功能

- **每秒刷新**：顶部数字卡片（CPU、内存、GPU 计算、GPU 编码、显存、温度、功耗、磁盘剩余、负载）和每个 CPU 核的利用率条。
- **10 张曲线图**：CPU（含等待磁盘）、GPU（计算 SM、显存带宽、NVENC 编码、NVDEC 解码分开画）、内存、显存、GPU 温度、功耗、磁盘吞吐、磁盘繁忙度、磁盘剩余、网络。鼠标移上去显示那一秒的数值。
- **历史回看**：1 分钟到 24 小时任选，或者选一个时间点回看。时间范围长时，利用率显示峰值，短暂的尖峰不会被平均掉。
- **进程列表**：占 CPU 最多的 5 个进程，以及正在用 GPU 的进程（各自的计算、编码、解码、显存）。
- **任务记录**：用 `sysmon-run "任务名" -- <命令>` 跑长任务，图上自动标出开始和结束，并永久记下这次任务的用时、退出码、CPU/GPU 平均和峰值、显存、磁盘读写量。点一行就跳到那段曲线。
- **告警**：磁盘剩余少于 10%、GPU 温度超过 80°C、内存剩余少于 5%、采集服务停了，都会在 Kiro Crew 的铃铛里提醒，同一个问题每 30 分钟最多提醒一次。

## 快速安装

需要：Linux + systemd、Python 3.8+、已经装好并在运行的 Kiro Crew（0.12 以上）、能用 `sudo`。有 NVIDIA 显卡和 `nvidia-smi` 时才有 GPU 图。

在 **Kiro Crew 之外的终端**里（SSH、AWS SSM、本机终端都行；不要用 Kiro Crew 仪表板里的内置终端），以平时运行 Kiro Crew 的普通用户运行：

```bash
git clone https://github.com/liangyimingcom/kirocrew-sysmon.git
cd kirocrew-sysmon
bash install.sh
```

装完刷新 Kiro Crew 仪表板，侧边栏出现「资源监控」就成功了。

详细步骤、可选参数、升级和卸载见 **[安装手册](docs/INSTALL.md)**。

## 文档

| 文档 | 内容 |
|---|---|
| [安装手册](docs/INSTALL.md) | 环境要求、安装步骤、验证、升级、卸载 |
| [使用说明书](docs/USAGE.md) | 页面上每一块怎么看、`sysmon-run` 记录任务、告警、配置项 |
| [常见问题](docs/TROUBLESHOOTING.md) | 侧边栏没出现、页面没数据、GPU 图是空的等 |
| [设计说明](docs/ARCHITECTURE.md) | 组成部分、数据文件、接口，想改代码时看 |
| [更新记录](CHANGELOG.md) | 各版本改了什么 |

## 目录结构

```
kirocrew-sysmon/
├── install.sh / uninstall.sh   安装、卸载
├── collector/collector.py      采集服务（systemd 常驻，每秒采样）
├── bin/sysmon-run              包一层长任务，自动记录资源
├── bin/sysmon-mark             手动在图上打标记
├── app/                        Kiro Crew 应用（界面、后端、告警定时任务）
├── extras/render-scratch/      可选：把 EC2 实例存储挂成临时盘
├── extras/gpu-check/           可选：查无头 Chrome 有没有用上 GPU
└── docs/                       文档
```

## 安全与隐私

- 采集服务只读 `/proc`、`/sys` 和 `nvidia-smi`，以普通用户运行，不开任何网络端口。
- 数据只存在本机，只能通过已登录的 Kiro Crew 仪表板看到。
- 进程列表会显示进程的命令行。如果你的某个命令把密码、密钥当参数传进去，它会出现在页面上（只在最新快照里，不进历史）。

## 许可证

[MIT](LICENSE)
