"""kirocrew-sysmon 应用后端：只读采集服务（kirocrew-sysmon.service）写出的数据。

GET /api/apps/sysmon/latest              最新一秒的快照
GET /api/apps/sysmon/history?range=300   历史曲线（自动降采样到约 600 个点），附带标记
    &end=<unix 秒>                        回看某个时间点之前的一段
GET /api/apps/sysmon/renders             任务资源小结（最新的在前）
"""
import asyncio
import json
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from aiohttp import web

MAX_RANGE = 24 * 3600
POINTS = 600


def data_dir() -> Path:
    """和采集服务用同一个数据目录：环境变量 > ~/.config/kirocrew-sysmon.env > 默认。"""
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


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    handler: Callable


def _authed(request: web.Request) -> bool:
    return request.get("user") is not None


def _read_latest() -> dict[str, Any]:
    try:
        d = json.loads((data_dir() / "latest.json").read_text())
    except (OSError, ValueError):
        return {"ts": 0, "missing": True, "data_dir": str(data_dir())}
    d["age"] = round(time.time() - d.get("ts", 0), 1)
    return d


def _read_history(seconds: int, end: int | None) -> dict[str, Any]:
    end = int(end or time.time())
    start = end - seconds
    bucket = max(1, seconds // POINTS)
    db_path = data_dir() / "metrics.db"
    if not db_path.exists():
        return {"bucket": bucket, "start": start, "end": end, "cols": ["ts"], "rows": [], "markers": []}
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2)
    try:
        cols = [r[1] for r in db.execute("PRAGMA table_info(m)") if r[1] != "ts"]
        if bucket == 1:
            q = f"SELECT ts, {', '.join(cols)} FROM m WHERE ts > ? AND ts <= ? ORDER BY ts"
        else:
            # 降采样取平均；利用率类取峰值，免得短暂峰值被抹平
            peak = {"cpu", "gpu", "gpu_enc", "gpu_dec", "d0_util", "d1_util", "gpu_temp"}
            sel = ", ".join(f"MAX({c})" if c in peak else f"AVG({c})" for c in cols)
            q = f"SELECT (ts / {bucket}) * {bucket} AS b, {sel} FROM m WHERE ts > ? AND ts <= ? GROUP BY b ORDER BY b"
        rows = db.execute(q, (start, end)).fetchall()
    finally:
        db.close()
    markers = []
    try:
        for line in (data_dir() / "markers.jsonl").read_text().splitlines():
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if start - 86400 <= m.get("ts", 0) <= end:
                markers.append(m)
    except OSError:
        pass
    return {"bucket": bucket, "start": start, "end": end, "cols": ["ts"] + cols,
            "rows": [[round(x, 3) if isinstance(x, float) else x for x in r] for r in rows],
            "markers": markers[-200:]}


def _read_renders(limit: int = 200) -> list[dict[str, Any]]:
    out = []
    try:
        lines = (data_dir() / "renders.jsonl").read_text().splitlines()
    except OSError:
        return out
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    out.reverse()
    return out


async def latest(request: web.Request, ctx: Any) -> web.Response:
    if not _authed(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    return web.json_response(await asyncio.to_thread(_read_latest), headers={"Cache-Control": "no-store"})


async def history(request: web.Request, ctx: Any) -> web.Response:
    if not _authed(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    try:
        seconds = max(10, min(int(request.query.get("range", "300")), MAX_RANGE))
        end = request.query.get("end")
        end_i = int(float(end)) if end else None
    except ValueError:
        return web.json_response({"error": "bad range or end"}, status=400)
    try:
        body = await asyncio.to_thread(_read_history, seconds, end_i)
    except sqlite3.Error as e:
        return web.json_response({"error": f"读历史失败：{e}"}, status=503)
    return web.json_response(body, headers={"Cache-Control": "no-store"})


async def renders(request: web.Request, ctx: Any) -> web.Response:
    if not _authed(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    return web.json_response({"renders": await asyncio.to_thread(_read_renders)},
                             headers={"Cache-Control": "no-store"})


def register_routes(ctx: Any) -> list[Route]:
    return [Route("GET", "/latest", latest), Route("GET", "/history", history),
            Route("GET", "/renders", renders)]
