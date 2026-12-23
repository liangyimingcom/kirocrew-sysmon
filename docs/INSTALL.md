# 安装手册

本手册说明怎么把「资源监控」装到一台运行 Kiro Crew 的 Linux 机器上，以及怎么验证、升级和卸载。整个安装大约 2 分钟。

## 1. 它由哪几部分组成

安装后机器上会多出三样东西，各管一件事：

| 部分 | 作用 | 装在哪里 |
|---|---|---|
| 采集服务 `kirocrew-sysmon.service` | 每秒采样一次，写进本机的 SQLite | systemd 系统服务，以你的普通用户身份运行 |
| 命令行工具 `sysmon-run`、`sysmon-mark` | 记录长任务、在图上打标记 | `/usr/local/bin/` |
| Kiro Crew 应用「资源监控」 | 在仪表板里画图、发告警 | Kiro Crew 的应用目录 |

采集服务和 Kiro Crew 网关是分开的：网关升级或重启时，采集不会断档。

## 2. 环境要求

| 项目 | 要求 | 怎么检查 |
|---|---|---|
| 操作系统 | Linux，带 systemd | `systemctl --version` |
| Python | 3.8 或更高，带 `sqlite3` 模块（系统自带的 Python 一般都有） | `python3 --version` |
| Kiro Crew | 已安装并正在运行，0.12 或更高 | `kirocrew --version`、`kirocrew status` |
| 权限 | 能用 `sudo`（安装系统服务时用一次） | `sudo -v` |
| GPU（可选） | NVIDIA 显卡，装好驱动，有 `nvidia-smi` | `nvidia-smi` |
| git | 用来下载 | `git --version` |

没有 NVIDIA 显卡也能装，只是 GPU 相关的图是空的。macOS 和 Windows 不支持。

## 3. 安装前必读：在哪个终端里运行

**请在 Kiro Crew 之外的终端里运行安装命令**，例如：

- SSH 登录到这台机器的终端
- AWS Systems Manager（SSM）Session Manager 的终端
- 机器本身的桌面终端

**不要**在 Kiro Crew 仪表板里的内置终端运行，也不要让 Kiro Crew 的代理替你运行。它们都跑在沙箱里，网关会拒绝来自沙箱的应用安装请求，报错是：

```
❌ gateway refused: The gateway could not verify this process as the local owner.
```

另外，请用**平时运行 Kiro Crew 的那个普通用户**运行，不要写成 `sudo bash install.sh`。脚本需要 root 的步骤会自己调用 `sudo`。

## 4. 安装步骤

### 第 1 步：下载

```bash
cd ~
git clone https://github.com/liangyimingcom/kirocrew-sysmon.git
cd kirocrew-sysmon
```

下载下来的目录以后升级还要用，不要删。

### 第 2 步：运行安装脚本

```bash
bash install.sh
```

脚本依次做这些事：

1. 检查 Python、systemd、`nvidia-smi` 和 `kirocrew` 命令。
2. 把采集程序和命令行工具复制到 `~/.local/share/kirocrew-sysmon-bin/`。
3. 写配置文件 `~/.config/kirocrew-sysmon.env`。如果已有，会先备份成 `.bak.<时间戳>`。
4. 安装并启动系统服务 `kirocrew-sysmon.service`（这一步会要你输入 `sudo` 密码），然后等第一批数据写出来。
5. 把 `sysmon-run`、`sysmon-mark` 链接到 `/usr/local/bin/`。
6. 安装并启用 Kiro Crew 应用 `sysmon`。已经装过的话改为更新。

看到 `完成。刷新 Kiro Crew 仪表板，侧边栏会出现「资源监控」。` 就是装好了。

### 第 3 步：打开应用

刷新 Kiro Crew 仪表板页面，侧边栏的应用区会出现「资源监控」，点开即可。

## 5. 可选参数

```bash
bash install.sh --retain-hours 72          # 曲线保留 72 小时（默认 24）
bash install.sh --data /data/sysmon        # 换数据目录（默认 ~/.local/share/kirocrew-sysmon）
bash install.sh --scratch /mnt/scratch     # 第二块要重点看的盘的挂载点（默认 /mnt/render-scratch）
bash install.sh --no-app                   # 只装采集服务和命令行工具
bash install.sh --app-only                 # 只装 / 更新 Kiro Crew 应用
```

**磁盘空间：** 每秒一行，24 小时大约 25 MB，保留 72 小时大约 75 MB。数据目录请放在持久盘上（比如 EBS），不要放在实例存储这类停机就清空的盘上，否则历史和任务记录会丢。

**关于「第二块盘」：** 除了系统盘，图上还会显示一块盘的读写和剩余空间。如果 `--scratch` 指定的路径已经挂载，就显示它；否则自动挑机器上最大的另一块盘；只有一块盘时这部分是空的。

## 6. 可选：把 EC2 实例存储挂成临时盘

如果你的 EC2 实例带本地 NVMe 实例存储（比如 g4dn、g5、c5d、m5d 等型号），可以把它挂成临时盘，用来放渲染中间帧、编码缓存，速度比 EBS 快很多。

```bash
sudo bash extras/render-scratch/setup-render-scratch.sh
```

它会把第一块实例存储盘格式化成 XFS，挂到 `/mnt/render-scratch`，并装一个开机服务，实例停止再启动后自动重新格式化并挂载。

> ⚠ **实例停止、休眠或终止后，这块盘上的所有文件都会被清空。** 只放能重新生成的临时文件，源素材、成片、项目文件、备份都留在 EBS 上。

装完这一步后，资源监控会自动把它当作「第二块盘」显示，剩余空间少于 10% 时会告警。

## 7. 验证安装

```bash
systemctl is-active kirocrew-sysmon         # 应输出 active
ls -l ~/.local/share/kirocrew-sysmon/       # latest.json 的时间应在一两秒内
kirocrew app list | grep sysmon             # 应显示 enabled
sysmon-run "安装测试" -- sleep 5            # 跑一个 5 秒的测试任务
```

最后一条跑完几秒后，应用页面下方的「任务记录」里会出现一行「安装测试」，用时 5 秒，结果「✅ 完成」。

## 8. 升级

```bash
cd ~/kirocrew-sysmon
git pull
bash install.sh
```

安装脚本会覆盖程序文件，重启采集服务，并把应用更新到新版本。数据和任务记录都会保留。如果更新后页面没变，运行一次 `kirocrew restart`。

## 9. 卸载

```bash
cd ~/kirocrew-sysmon
bash uninstall.sh            # 删除服务、命令行工具和应用，保留数据
bash uninstall.sh --purge    # 连数据和配置一起删除
```

卸载不会动「可选：实例存储临时盘」那一步装的 `render-scratch.service`。要去掉它：

```bash
sudo systemctl disable --now render-scratch.service
sudo rm /etc/systemd/system/render-scratch.service /usr/local/sbin/render-scratch-mount
sudo systemctl daemon-reload
```

## 10. 装不上？

见 [常见问题](TROUBLESHOOTING.md)。
