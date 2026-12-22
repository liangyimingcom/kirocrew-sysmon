# 常见问题

## 装完后侧边栏没有「资源监控」

1. 先确认应用装上了：

   ```bash
   kirocrew app list | grep sysmon
   ```

   - **没有这一行**：应用没装上。最常见的原因是在 Kiro Crew 的内置终端里运行了安装脚本，网关拒绝了，报 `gateway refused: The gateway could not verify this process as the local owner`。换 SSH / SSM 终端，运行 `bash install.sh --app-only`。
   - **显示 disabled**：运行 `kirocrew app enable sysmon`。
   - **显示 enabled**：刷新仪表板页面（浏览器里按 Ctrl+Shift+R 强制刷新）。还没有的话运行 `kirocrew restart`。

2. 如果 Kiro Crew 设置了不允许第三方应用（`agent.apps_allow_third_party=false`），带后端的应用会被拒绝加载，需要管理员放开。

## 页面显示「还没有数据：采集服务 kirocrew-sysmon.service 没在运行」

```bash
systemctl status kirocrew-sysmon
sudo journalctl -u kirocrew-sysmon -n 50 --no-pager
```

- 服务没装：运行 `bash install.sh --no-app`。
- 服务在跑但页面还是没数据：比较页面提示里的「应用读的数据目录」和日志第一行 `kirocrew-sysmon: data=...` 是否一致。不一致说明 `~/.config/kirocrew-sysmon.env` 不在运行 Kiro Crew 的那个用户的家目录下。请用运行 Kiro Crew 的同一个用户重新运行 `install.sh`。

## 页面提示「N 秒前，采集服务可能停了」

采集服务停了或卡住了。运行 `sudo systemctl restart kirocrew-sysmon`，再看上面的日志。服务设置了自动重启，一般挂了 3 秒后会自己起来。

## 页面显示「读不到数据：…403」或「401」

仪表板登录过期了，刷新页面重新登录即可。

## GPU 的图全是空的

- 运行 `nvidia-smi`，确认显卡驱动正常。
- 如果 `nvidia-smi` 是装了驱动之后才有的，重启一下采集服务：`sudo systemctl restart kirocrew-sysmon`。
- 没有 NVIDIA 显卡的机器，GPU 图本来就是空的。目前不支持 AMD 和 Intel 显卡。

## GPU 编码 / 解码一直是 0

说明没有程序在用 GPU 的硬件编解码单元。ffmpeg 要明确指定才会用：编码用 `-c:v h264_nvenc`（或 `hevc_nvenc`），解码加 `-hwaccel cuda`。

## 「正在用 GPU 的进程」里，计算、编码那几列是「–」

`nvidia-smi pmon` 对那个进程没有给出数据，常见于刚启动或很空闲的进程，过几秒一般会有。显存一栏通常一直有值。

## 「第二块盘」显示的不是我想要的那块

在 `~/.config/kirocrew-sysmon.env` 里把 `SYSMON_SCRATCH` 设成那块盘的挂载点，然后 `sudo systemctl restart kirocrew-sysmon`。只有挂载点存在并且已经挂上时才会用它；否则会自动挑最大的另一块盘。

## 网络曲线一直是 0

自动识别的网卡不对。用 `ip -br link` 查网卡名，在配置文件里设 `SYSMON_IFACE=<网卡名>`，然后重启采集服务。

## 「任务记录」里没有出现刚跑完的任务

- 任务记录是在任务结束后几秒内生成的，等 5 秒再刷新。
- 确认命令是用 `sysmon-run "名字" -- <命令>` 跑的，`--` 不能少。
- 采集服务当时必须在运行：它是靠那段时间的采样算统计的。

## `sysmon-run` 报 `MODULE_NOT_FOUND`、`No such file or directory`

这是被包的命令本身的报错，通常是相对路径不对。`sysmon-run` 不会切换目录，先 `cd` 到项目目录再运行。任务记录里会照实记成失败，退出码不为 0。

## 告警没有推到铃铛

- 在 Kiro Crew 的「日程」页面，确认 `sysmon/sysmon-alerts` 存在并且没有暂停。
- 页面顶部的红条和铃铛用的是同一份告警状态；如果红条有、铃铛没有，看这个定时任务的运行记录有没有报错。
- 同一个问题 30 分钟内只提醒一次，这是设计如此。

## 采集服务占多少资源？

大约占 1 个 CPU 核的 1~2%，内存 16~30 MB。服务以低优先级运行（`Nice=10`，磁盘 IO 优先级 idle），并且限制最多 300 MB 内存，不会和你的任务抢资源。

## 还是解决不了

到仓库提 Issue，附上这些输出：

```bash
kirocrew --version
kirocrew app list | grep sysmon
systemctl status kirocrew-sysmon --no-pager
sudo journalctl -u kirocrew-sysmon -n 50 --no-pager
cat ~/.config/kirocrew-sysmon.env
```
