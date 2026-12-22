#!/usr/bin/env python3
"""kirocrew-sysmon 采集服务：每秒采样 CPU / 内存 / 磁盘 / 网络 / NVIDIA GPU。

由 systemd 的 kirocrew-sysmon.service 常驻运行，不依赖 Kiro Crew 网关。
数据写到 $SYSMON_DATA（默认 ~/.local/share/kirocrew-sysmon）：
  metrics.db     每秒一行的历史（SQLite，默认保留 24 小时）
  latest.json    最新一秒的完整快照（含每核、进程、GPU 进程、告警）
  markers.jsonl  渲染 / 任务标记（sysmon-mark、sysmon-run 追加）
  renders.jsonl  每段任务的资源小结（永久保留）
  alerts.json    告警状态
只用 Python 标准库，Python 3.8+。

可用环境变量（安装脚本写在 ~/.config/kirocrew-sysmon.env）：
  SYSMON_DATA           数据目录
  SYSMON_RETAIN_HOURS   曲线保留小时数，默认 24
  SYSMON_SCRATCH        第二块要看的盘的挂载点（如渲染临时盘），默认 /mnt/render-scratch；没挂载就自动挑一块别的数据盘
  SYSMON_IFACE          网卡名，默认用默认路由所在网卡
  SYSMON_ALERT_DISK_FREE_PCT / SYSMON_ALERT_GPU_TEMP / SYSMON_ALERT_MEM_FREE_PCT  告警阈值
"""
import json
import os
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

DATA = Path(os.environ.get("SYSMON_DATA") or Path.home() / ".local" / "share" / "kirocrew-sysmon")
RETAIN_SECS = int(float(os.environ.get("SYSMON_RETAIN_HOURS", "24")) * 3600)
SCRATCH = os.environ.get("SYSMON_SCRATCH", "/mnt/render-scratch")
CLK_TCK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")

ALERT_DISK_FREE_PCT = float(os.environ.get("SYSMON_ALERT_DISK_FREE_PCT", "10"))
ALERT_GPU_TEMP = float(os.environ.get("SYSMON_ALERT_GPU_TEMP", "80"))
ALERT_MEM_FREE_PCT = float(os.environ.get("SYSMON_ALERT_MEM_FREE_PCT", "5"))
ALERT_HOLD_SECS = 10        # 连续超过这么久才算触发
ALERT_REPEAT_SECS = 1800    # 一直没恢复时，每 30 分钟最多再提醒一次

COLS = [
    "cpu", "iowait", "load1", "mem_used", "mem_total", "mem_pct", "swap_used",
    "d0_r", "d0_w", "d0_util", "d1_r", "d1_w", "d1_util",
    "root_free", "root_free_pct", "scratch_free", "scratch_free_pct",
    "net_rx", "net_tx",
    "gpu", "gpu_membw", "gpu_enc", "gpu_dec", "vram_used", "vram_total",
    "gpu_temp", "gpu_power", "gpu_clock",
]


# ---------- 设备自动识别 ----------
def mount_source(path):
    """挂载点 -> /dev 下的设备名（取最长匹配的挂载项）。"""
    best, dev = "", None
    try:
        with open("/proc/self/mounts") as f:
            for line in f:
                src, mnt = line.split()[:2]
                mnt = mnt.replace("\\040", " ")
                if src.startswith("/dev/") and (path == mnt or path.startswith(mnt.rstrip("/") + "/")) and len(mnt) > len(best):
                    best, dev = mnt, src
    except OSError:
        pass
    return os.path.realpath(dev) if dev else None


def whole_disk(devpath):
    """/dev/nvme0n1p1 -> nvme0n1；/dev/sda1 -> sda；LVM/dm 设备保持原名。"""
    if not devpath:
        return None
    name = os.path.basename(devpath)
    sys_path = f"/sys/class/block/{name}"
    if os.path.exists(os.path.join(sys_path, "partition")):
        return os.path.basename(os.path.dirname(os.path.realpath(sys_path)))
    return name


def list_disks():
    out = []
    for name in sorted(os.listdir("/sys/block")):
        if name.startswith(("loop", "ram", "zram", "sr", "fd", "md", "dm-")):
            continue
        try:
            size = int(open(f"/sys/block/{name}/size").read()) * 512
        except (OSError, ValueError):
            continue
        if size > 0:
            out.append((name, size))
    return out


def disk_model(name):
    try:
        return open(f"/sys/block/{name}/device/model").read().strip()
    except OSError:
        return ""


def detect_disks():
    root = whole_disk(mount_source("/"))
    scratch_mounted = os.path.ismount(SCRATCH)
    second = whole_disk(mount_source(SCRATCH)) if scratch_mounted else None
    if not second or second == root:
        others = [d for d in list_disks() if d[0] != root]
        second = max(others, key=lambda d: d[1])[0] if others else None
    return {
        "d0": root, "d1": second,
        "labels": {
            "d0": f"系统盘 {root or '?'}",
            "d1": (f"{'渲染盘' if scratch_mounted else '数据盘'} {second}" + (f"（{disk_model(second)}）" if disk_model(second) else "")) if second else "",
        },
        "scratch_path": SCRATCH if scratch_mounted else "",
    }


def default_iface():
    if os.environ.get("SYSMON_IFACE"):
        return os.environ["SYSMON_IFACE"]
    try:
        with open("/proc/net/route") as f:
            for line in list(f)[1:]:
                p = line.split()
                if p[1] == "00000000":
                    return p[0]
    except OSError:
        pass
    return "eth0"


# ---------- 采样 ----------
def read_cpu():
    out = {}
    with open("/proc/stat") as f:
        for line in f:
            if line.startswith("cpu"):
                p = line.split()
                out[p[0]] = list(map(int, p[1:9]))
    return out


def cpu_pct(a, b):
    d = [y - x for x, y in zip(a, b)]
    total = sum(d) or 1
    return 100.0 * (total - d[3] - d[4]) / total, 100.0 * d[4] / total


def read_mem():
    m = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            m[k] = int(v.split()[0])
    gib = 1024 * 1024
    used = m["MemTotal"] - m.get("MemAvailable", m["MemFree"])
    return used / gib, m["MemTotal"] / gib, 100.0 * used / m["MemTotal"], (m["SwapTotal"] - m["SwapFree"]) / gib


def read_disks(names):
    out = {}
    with open("/proc/diskstats") as f:
        for line in f:
            p = line.split()
            if p[2] in names:
                out[p[2]] = (int(p[5]), int(p[9]), int(p[12]))
    return out


def read_net(iface):
    with open("/proc/net/dev") as f:
        for line in f:
            if line.strip().startswith(iface + ":"):
                p = line.split(":", 1)[1].split()
                return int(p[0]), int(p[8])
    return 0, 0


def disk_free(path):
    if not path or (path != "/" and not os.path.ismount(path)):
        return None, None
    s = os.statvfs(path)
    free = s.f_bavail * s.f_frsize
    total = s.f_blocks * s.f_frsize or 1
    return free / 1024 ** 3, 100.0 * free / total


def read_procs():
    out = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat") as f:
                s = f.read()
            comm = s[s.index("(") + 1:s.rindex(")")]
            rest = s[s.rindex(")") + 2:].split()
            out[int(name)] = (int(rest[11]) + int(rest[12]), int(rest[21]) * PAGE, comm)
        except (OSError, ValueError, IndexError):
            pass
    return out


def cmdline(pid, limit=160):
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode(errors="replace").strip()[:limit]
    except OSError:
        return ""


class GpuReader(threading.Thread):
    """常驻一个 nvidia-smi，每秒读一行整卡数据。没有 nvidia-smi 就什么都不做。"""
    FIELDS = ("utilization.gpu,utilization.memory,utilization.encoder,utilization.decoder,"
              "memory.used,memory.total,temperature.gpu,power.draw,clocks.sm,power.limit,name")

    def __init__(self):
        super().__init__(daemon=True, name="gpu")
        self.values, self.at, self.limit, self.name = None, 0, None, ""

    def run(self):
        while True:
            try:
                p = subprocess.Popen(["nvidia-smi", f"--query-gpu={self.FIELDS}",
                                      "--format=csv,noheader,nounits", "-lms", "1000"],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                for line in p.stdout:
                    parts = [x.strip() for x in line.split(",")]
                    if len(parts) < 11:
                        continue
                    v = []
                    for x in parts[:10]:
                        try:
                            v.append(float(x))
                        except ValueError:
                            v.append(None)
                    self.values, self.limit, self.name, self.at = v[:9], v[9], parts[10], time.time()
                p.wait()
            except FileNotFoundError:
                return
            time.sleep(2)


class GpuProcReader(threading.Thread):
    """每 5 秒跑一次 nvidia-smi pmon，拿每个进程的 SM / 编码 / 解码 / 显存。"""

    def __init__(self):
        super().__init__(daemon=True, name="gpuproc")
        self.procs = []

    def run(self):
        while True:
            try:
                out = subprocess.run(["nvidia-smi", "pmon", "-c", "1", "-s", "um"],
                                     capture_output=True, text=True, timeout=15).stdout
            except FileNotFoundError:
                return
            except (OSError, subprocess.SubprocessError):
                out = ""
            header, rows = None, []
            for line in out.splitlines():
                if line.startswith("#"):
                    header = header or line.lstrip("#").split()
                    continue
                p = line.split()
                if not header or len(p) < len(header):
                    continue
                d = dict(zip(header, p))
                if not d.get("pid", "-").isdigit():
                    continue

                def num(k):
                    try:
                        return float(d[k])
                    except (KeyError, ValueError):
                        return None
                rows.append({"pid": int(d["pid"]), "type": d.get("type", ""), "sm": num("sm"), "mem": num("mem"),
                             "enc": num("enc"), "dec": num("dec"), "vram_mb": num("fb"),
                             "name": d.get("command", ""), "cmd": cmdline(int(d["pid"]))})
            self.procs = rows
            time.sleep(5)


class Alerts:
    """判断阈值；每次「该提醒了」给一个递增 seq，Kiro Crew 应用里的定时脚本按 seq 去重发提醒。"""

    def __init__(self, path):
        self.path = path
        try:
            self.state = json.loads(path.read_text())
        except (OSError, ValueError):
            self.state = {}

    def update(self, now, checks):
        changed = False
        for key, (bad, text) in checks.items():
            s = self.state.setdefault(key, {"active": False, "seq": 0, "since": None, "bad_since": None})
            if bad:
                s["bad_since"] = s["bad_since"] or now
                if not s["active"] and now - s["bad_since"] >= ALERT_HOLD_SECS:
                    s.update(active=True, since=now, seq=s["seq"] + 1, notified_at=now, text=text)
                    changed = True
                elif s["active"] and now - s.get("notified_at", now) >= ALERT_REPEAT_SECS:
                    s.update(seq=s["seq"] + 1, notified_at=now, text=text)
                    changed = True
                elif s["active"]:
                    s["text"] = text
            else:
                if s["active"]:
                    changed = True
                s.update(active=False, since=None, bad_since=None)
        if changed:
            write_json(self.path, self.state)
        return [dict(key=k, **v) for k, v in self.state.items() if v.get("active")]


class RenderSummaries:
    """把成对的 start / end 标记变成一条永久保留的任务小结（renders.jsonl）。"""

    STATS = [
        ("cpu_avg", "AVG(cpu)"), ("cpu_max", "MAX(cpu)"), ("iowait_avg", "AVG(iowait)"),
        ("gpu_avg", "AVG(gpu)"), ("gpu_max", "MAX(gpu)"),
        ("enc_avg", "AVG(gpu_enc)"), ("enc_max", "MAX(gpu_enc)"), ("dec_avg", "AVG(gpu_dec)"),
        ("vram_max", "MAX(vram_used)"), ("mem_max", "MAX(mem_used)"),
        ("gpu_temp_max", "MAX(gpu_temp)"), ("gpu_power_avg", "AVG(gpu_power)"), ("load_avg", "AVG(load1)"),
        ("d0_read_gb", "SUM(d0_r)/1000"), ("d0_write_gb", "SUM(d0_w)/1000"),
        ("d1_read_gb", "SUM(d1_r)/1000"), ("d1_write_gb", "SUM(d1_w)/1000"),
        ("samples", "COUNT(*)"),
    ]

    def __init__(self, db):
        self.db, self.path, self.done = db, DATA / "renders.jsonl", set()
        try:
            for line in self.path.read_text().splitlines():
                try:
                    r = json.loads(line)
                    self.done.add((r.get("group"), r.get("start")))
                except ValueError:
                    pass
        except OSError:
            pass

    def scan(self):
        try:
            lines = (DATA / "markers.jsonl").read_text().splitlines()
        except OSError:
            return
        open_ = {}
        for line in lines:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            key = m.get("group") or m.get("text")
            if m.get("kind") == "start":
                open_[key] = m
            elif m.get("kind") == "end" and key in open_:
                s = open_.pop(key)
                if (key, s["ts"]) not in self.done:
                    self.summarize(key, s, m)

    def summarize(self, key, s, e):
        q = f"SELECT {', '.join(sql for _, sql in self.STATS)} FROM m WHERE ts >= ? AND ts <= ?"
        vals = self.db.execute(q, (int(s["ts"]), int(e["ts"]))).fetchone()
        name = s["group"].split(" #")[0] if s.get("group") else s.get("text", "")
        rec = {"group": key, "name": name, "start": s["ts"], "end": e["ts"], "secs": round(e["ts"] - s["ts"], 1),
               "code": e.get("code"), "start_text": s.get("text"), "end_text": e.get("text")}
        for (k, _), v in zip(self.STATS, vals):
            rec[k] = round(v, 2) if isinstance(v, float) else v
        with open(self.path, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.done.add((key, s["ts"]))


def write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False))
    os.replace(tmp, path)


def prune_markers(now):
    path = DATA / "markers.jsonl"
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return
    keep = []
    for line in lines:
        try:
            if json.loads(line).get("ts", 0) >= now - RETAIN_SECS:
                keep.append(line)
        except ValueError:
            pass
    if len(keep) != len(lines):
        tmp = path.with_suffix(".tmp")
        tmp.write_text("".join(x + "\n" for x in keep))
        os.replace(tmp, path)


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "metrics.db")
    db.execute("PRAGMA journal_mode=WAL")
    db.execute(f"CREATE TABLE IF NOT EXISTS m (ts INTEGER PRIMARY KEY, {', '.join(c + ' REAL' for c in COLS)})")
    have = {r[1] for r in db.execute("PRAGMA table_info(m)")}
    for c in COLS:
        if c not in have:
            db.execute(f"ALTER TABLE m ADD COLUMN {c} REAL")
    db.commit()

    disks, iface = detect_disks(), default_iface()
    print(f"kirocrew-sysmon: data={DATA} disks={disks['d0']},{disks['d1']} iface={iface} scratch={disks['scratch_path'] or '-'}", flush=True)
    alerts, renders = Alerts(DATA / "alerts.json"), RenderSummaries(db)
    gpu, gpuproc = GpuReader(), GpuProcReader()
    gpu.start()
    gpuproc.start()

    names = {d for d in (disks["d0"], disks["d1"]) if d}
    prev_cpu, prev_disk, prev_net, prev_procs = read_cpu(), read_disks(names), read_net(iface), read_procs()
    prev_t, last_prune, last_scan, last_detect = time.time(), 0, 0, time.time()
    nxt = int(time.time()) + 1
    while True:
        time.sleep(max(0.0, nxt - time.time()))
        nxt = max(nxt + 1, int(time.time()))
        now = time.time()
        if now - last_detect > 60:   # 临时盘可能晚于本服务挂上，每分钟重新识别一次
            nd = detect_disks()
            if nd != disks:
                disks, names = nd, {d for d in (nd["d0"], nd["d1"]) if d}
                prev_disk = read_disks(names)
            last_detect = now
        dt = (now - prev_t) or 1
        cpu, disk, net, procs = read_cpu(), read_disks(names), read_net(iface), read_procs()

        total, iowait = cpu_pct(prev_cpu["cpu"], cpu["cpu"])
        cores = [round(cpu_pct(prev_cpu[k], cpu[k])[0], 1)
                 for k in sorted((k for k in cpu if k != "cpu" and k in prev_cpu), key=lambda s: int(s[3:]))]
        mem_used, mem_total, mem_pct, swap = read_mem()
        row = dict(cpu=total, iowait=iowait, load1=os.getloadavg()[0], mem_used=mem_used,
                   mem_total=mem_total, mem_pct=mem_pct, swap_used=swap)
        for key in ("d0", "d1"):
            dev = disks[key]
            a, b = prev_disk.get(dev), disk.get(dev)
            ok = a and b
            row[key + "_r"] = (b[0] - a[0]) * 512 / dt / 1e6 if ok else None
            row[key + "_w"] = (b[1] - a[1]) * 512 / dt / 1e6 if ok else None
            row[key + "_util"] = min(100.0, (b[2] - a[2]) / (dt * 10)) if ok else None
        row["root_free"], row["root_free_pct"] = disk_free("/")
        row["scratch_free"], row["scratch_free_pct"] = disk_free(disks["scratch_path"])
        row["net_rx"] = (net[0] - prev_net[0]) / dt / 1e6
        row["net_tx"] = (net[1] - prev_net[1]) / dt / 1e6
        g = gpu.values if gpu.values and now - gpu.at < 5 else [None] * 9
        for k, v in zip(["gpu", "gpu_membw", "gpu_enc", "gpu_dec", "vram_used", "vram_total",
                         "gpu_temp", "gpu_power", "gpu_clock"], g):
            row[k] = v
        if row["vram_used"] is not None:
            row["vram_used"] /= 1024
            row["vram_total"] = (row["vram_total"] or 0) / 1024

        tops = []
        for pid, (ticks, rss, comm) in procs.items():
            p = prev_procs.get(pid)
            if p and p[2] == comm:
                pct = 100.0 * (ticks - p[0]) / CLK_TCK / dt
                if pct > 0:
                    tops.append((pct, pid, rss, comm))
        tops.sort(reverse=True)
        top_procs = [{"pid": pid, "cpu": round(pct, 1), "rss_gb": round(rss / 1024 ** 3, 2),
                      "name": comm, "cmd": cmdline(pid)} for pct, pid, rss, comm in tops[:5]]

        def low_free(k, label):
            pct = row[k + "_free_pct"]
            return (pct is not None and pct < ALERT_DISK_FREE_PCT,
                    f"{label}剩余空间只有 {pct or 0:.1f}%（{row[k + '_free'] or 0:.1f} GB）")

        active = alerts.update(now, {
            "disk_root": low_free("root", "系统盘 / "),
            "disk_scratch": low_free("scratch", f"{disks['scratch_path']} "),
            "gpu_temp": (row["gpu_temp"] is not None and row["gpu_temp"] > ALERT_GPU_TEMP,
                         f"GPU 温度 {row['gpu_temp'] or 0:.0f}°C，超过 {ALERT_GPU_TEMP:.0f}°C"),
            "mem": (100 - mem_pct < ALERT_MEM_FREE_PCT,
                    f"内存只剩 {100 - mem_pct:.1f}%（{mem_total - mem_used:.1f} GB）"),
        })

        ts = int(round(now))
        db.execute(f"INSERT OR REPLACE INTO m (ts, {', '.join(COLS)}) VALUES (?{', ?' * len(COLS)})",
                   [ts] + [row[c] for c in COLS])
        db.commit()
        write_json(DATA / "latest.json", dict(
            row, ts=ts, cores=cores, ncpu=len(cores), top_procs=top_procs, gpu_procs=gpuproc.procs,
            alerts=active, disk_labels=disks["labels"], scratch_path=disks["scratch_path"],
            gpu_name=gpu.name, gpu_power_limit=gpu.limit, has_gpu=gpu.values is not None))
        if now - last_scan >= 3:
            try:
                renders.scan()
            except (OSError, sqlite3.Error) as e:
                print(f"render summary failed: {e}", flush=True)
            last_scan = now
        if now - last_prune > 600:
            db.execute("DELETE FROM m WHERE ts < ?", (int(now) - RETAIN_SECS,))
            db.commit()
            prune_markers(now)
            last_prune = now
        prev_cpu, prev_disk, prev_net, prev_procs, prev_t = cpu, disk, net, procs, now


if __name__ == "__main__":
    main()
