"""kirocrew-sysmon 告警：每分钟看一次采集服务写的告警状态，有新的就在 Kiro Crew 铃铛里提醒。

阈值判断和「每 30 分钟最多提醒一次」由采集服务做，它给每次该提醒的事件编一个递增 seq；
这里只记住已经发过的 seq，避免重复提醒。
"""
import json
import os
import time
from pathlib import Path

STALE_SECS = 120


def data_dir() -> Path:
    if os.environ.get("SYSMON_DATA"):
        return Path(os.environ["SYSMON_DATA"])
    try:
        for line in (Path.home() / ".config" / "kirocrew-sysmon.env").read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() == "SYSMON_DATA" and v.strip():
                return Path(v.strip().strip('"').strip("'")).expanduser()
    except OSError:
        pass
    return Path.home() / ".local" / "share" / "kirocrew-sysmon"


def check(ctx):
    data = data_dir()
    if not data.exists():
        return  # 采集服务还没装：不提醒
    sent_path = data / "alerts-sent.json"
    try:
        state = json.loads((data / "alerts.json").read_text())
    except (OSError, ValueError):
        state = {}
    try:
        sent = json.loads(sent_path.read_text())
    except (OSError, ValueError):
        sent = {}

    msgs = []
    for key, s in state.items():
        if s.get("active") and s.get("seq", 0) > sent.get(key, 0):
            msgs.append(s.get("text", key))
            sent[key] = s["seq"]

    try:
        ts = json.loads((data / "latest.json").read_text()).get("ts", 0)
    except (OSError, ValueError):
        ts = 0
    stale = time.time() - ts > STALE_SECS
    if stale and time.time() - sent.get("_stale_at", 0) > 1800:
        msgs.append("资源采集服务已停止超过 2 分钟，监控图不再更新。检查：systemctl status kirocrew-sysmon.service")
        sent["_stale_at"] = time.time()
    if not stale:
        sent.pop("_stale_at", None)

    if msgs:
        ctx.notify("⚠️ 资源监控：\n" + "\n".join("• " + m for m in msgs))
    tmp = sent_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sent))
    tmp.replace(sent_path)
