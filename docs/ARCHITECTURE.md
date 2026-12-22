# 设计说明

给想改代码或排查深层问题的人看。

## 组成

```
          每秒                      读文件                     每秒 GET
/proc, /sys, nvidia-smi ──▶ collector.py ──▶ 数据目录 ◀── app/backend/routes.py ◀── app/ui/index.mjs（仪表板页面）
                            (systemd 服务)     ▲   ▲            （跑在 Kiro Crew 网关进程里）
                                               │   └── app/crons/alerts.py（每分钟，Kiro Crew 定时任务）──▶ 铃铛
                                 sysmon-run ───┘ 追加标记
```

- **采集服务和网关分开**：采集是独立的 systemd 服务，网关重启、升级时不断档；应用只读文件，不跑采集。
- **只用标准库**：采集服务、后端、告警脚本都只用 Python 标准库（后端用的 `aiohttp` 是网关自带的），不需要 `pip install`。
- **不开端口**：采集服务不监听任何端口，页面数据走 Kiro Crew 网关已有的登录鉴权。

## 数据文件

在 `$SYSMON_DATA`（默认 `~/.local/share/kirocrew-sysmon/`）。

### `metrics.db`

SQLite，WAL 模式，一张表 `m`，`ts`（Unix 秒）为主键，每秒一行：

| 列 | 单位 | 说明 |
|---|---|---|
| `cpu`、`iowait` | % | 总 CPU 利用率、等待磁盘 |
| `load1` | | 1 分钟负载 |
| `mem_used`、`mem_total`、`swap_used` | GiB | `mem_used` = 总量 − MemAvailable |
| `mem_pct` | % | |
| `d0_r`、`d0_w`、`d1_r`、`d1_w` | MB/s | 系统盘（d0）、第二块盘（d1）读写 |
| `d0_util`、`d1_util` | % | 磁盘繁忙度（io_ticks） |
| `root_free`、`scratch_free` | GiB | 剩余空间 |
| `root_free_pct`、`scratch_free_pct` | % | |
| `net_rx`、`net_tx` | MB/s | |
| `gpu`、`gpu_membw`、`gpu_enc`、`gpu_dec` | % | 第一块 GPU |
| `vram_used`、`vram_total` | GiB | |
| `gpu_temp` | °C | |
| `gpu_power` | W | |
| `gpu_clock` | MHz | SM 频率 |

每 10 分钟删除一次超过保留期的行。新版本加列时自动 `ALTER TABLE`，旧数据保留。

### `latest.json`

最新一秒：上表所有字段，加上 `ts`、`cores`（每核 %）、`ncpu`、`top_procs`、`gpu_procs`、`alerts`、`disk_labels`、`scratch_path`、`gpu_name`、`gpu_power_limit`、`has_gpu`。先写临时文件再改名，读的一方不会读到半个文件。

### `markers.jsonl`

一行一个标记：`{"ts": 1797933943.2, "text": "...", "kind": "start|end|info", "group": "...", "code": 0}`。`sysmon-run` 给每次运行生成唯一的 `group`（`任务名 #<开始的 Unix 秒>`）。

### `renders.jsonl`

采集服务每 3 秒扫一遍标记，遇到配对的 `start` / `end` 就从 `metrics.db` 算这段时间的统计，追加一行，之后永不删除。字段：`name`、`group`、`start`、`end`、`secs`、`code`、`cpu_avg`、`cpu_max`、`iowait_avg`、`gpu_avg`、`gpu_max`、`enc_avg`、`enc_max`、`dec_avg`、`vram_max`、`mem_max`、`gpu_temp_max`、`gpu_power_avg`、`load_avg`、`d0_read_gb`、`d0_write_gb`、`d1_read_gb`、`d1_write_gb`、`samples`。

### `alerts.json`、`alerts-sent.json`

采集服务判断阈值，在 `alerts.json` 里给每类告警维护 `active` 和递增的 `seq`。告警脚本记住每类已经发过的 `seq`（`alerts-sent.json`），只发更大的。这样「持续 10 秒才触发」「30 分钟最多一次」这些逻辑都在采集服务里，告警脚本是无状态的。

## 接口（应用后端）

都在 `/api/apps/sysmon/` 下，需要已登录的仪表板会话：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/latest` | `latest.json` 加 `age`（距今秒数）；没有数据时返回 `{"missing": true, "data_dir": "..."}` |
| GET | `/history?range=<秒>&end=<Unix 秒>` | `range` 10 到 86400；返回 `cols`、`rows`、`bucket`（每点秒数）、`markers` |
| GET | `/renders` | 最近 200 条任务记录，最新的在前 |

`history` 把结果降采样到约 600 个点：利用率类列取 `MAX`，其它取 `AVG`。

## 设备识别

- 系统盘：`/` 所在分区对应的整盘。
- 第二块盘：`$SYSMON_SCRATCH` 已挂载就用它所在的盘，否则取 `/sys/block` 里除系统盘外最大的一块。每分钟重新识别一次，所以临时盘比采集服务晚挂上也没关系。
- 网卡：`$SYSMON_IFACE`，否则取 `/proc/net/route` 里默认路由的网卡。
- GPU：常驻一个 `nvidia-smi --query-gpu ... -lms 1000`，每 5 秒跑一次 `nvidia-smi pmon` 取进程数据。多块 GPU 时只显示第一块。

## 本地开发

改界面时可以开 Kiro Crew 的应用开发模式，保存后约 1 秒自动刷新：

```bash
kirocrew app dev sysmon
```

改了 `app/backend/` 或 `app/crons/` 要重新安装应用（`bash install.sh --app-only`），后端代码在网关重启或应用停用再启用后才生效。

检查语法：

```bash
node --check app/ui/index.mjs
python3 -m py_compile collector/collector.py app/backend/routes.py app/crons/alerts.py bin/sysmon-run bin/sysmon-mark
bash -n install.sh uninstall.sh extras/render-scratch/setup-render-scratch.sh
```

不装服务、直接试跑采集程序：

```bash
SYSMON_DATA=/tmp/sysmon-test python3 collector/collector.py
```
