// kirocrew-sysmon「资源监控」：每秒刷新的本机资源曲线。数据来自采集服务 kirocrew-sysmon.service，经本应用后端读取。
import { useEffect, useRef } from 'react'
import { jsx as _jsx } from 'react/jsx-runtime'
import { useAppApi } from '@kirocrew/app-sdk'

const SERIES = ['#3b82f6', '#ef4444', '#22c55e', '#f59e0b', '#a855f7']
const RANGES = [['1 分钟', 60], ['5 分钟', 300], ['15 分钟', 900], ['1 小时', 3600], ['6 小时', 21600], ['24 小时', 86400]]
const CHARTS = [
  { t: 'CPU 利用率', u: '%', max: 100, s: [['cpu', '总计'], ['iowait', '等待磁盘']] },
  { t: 'GPU 利用率', u: '%', max: 100, s: [['gpu', '计算 SM'], ['gpu_membw', '显存带宽'], ['gpu_enc', '编码 NVENC'], ['gpu_dec', '解码 NVDEC']] },
  { t: '内存', u: 'GB', maxKey: 'mem_total', s: [['mem_used', '已用'], ['swap_used', 'Swap']] },
  { t: '显存', u: 'GB', maxKey: 'vram_total', s: [['vram_used', '已用']] },
  { t: 'GPU 温度', u: '°C', max: 90, s: [['gpu_temp', '温度']] },
  { t: 'GPU 功耗', u: 'W', maxKey: 'gpu_power_limit', s: [['gpu_power', '功耗']] },
  { t: '磁盘吞吐', u: 'MB/s', s: [['d0_r', '{d0} 读'], ['d0_w', '{d0} 写'], ['d1_r', '{d1} 读'], ['d1_w', '{d1} 写']] },
  { t: '磁盘繁忙度', u: '%', max: 100, s: [['d0_util', '{d0}'], ['d1_util', '{d1}']] },
  { t: '磁盘剩余', u: 'GB', s: [['root_free', '系统盘 /'], ['scratch_free', '{scratch}']] },
  { t: '网络', u: 'MB/s', s: [['net_rx', '下行'], ['net_tx', '上行']] },
]
const TILES = [
  ['CPU', l => l.cpu, '%', () => 100],
  ['内存', l => l.mem_used, 'GB', l => l.mem_total],
  ['GPU 计算', l => l.gpu, '%', () => 100],
  ['GPU 编码', l => l.gpu_enc, '%', () => 100],
  ['显存', l => l.vram_used, 'GB', l => l.vram_total],
  ['GPU 温度', l => l.gpu_temp, '°C', () => 90],
  ['GPU 功耗', l => l.gpu_power, 'W', l => l.gpu_power_limit || 70],
  ['系统盘剩余', l => l.root_free, 'GB', l => l.root_free_pct, true],
  ['临时盘剩余', l => l.scratch_free, 'GB', l => l.scratch_free_pct, true],
  ['负载', l => l.load1, '', l => l.ncpu || 16],
]

const CSS = `
.smon { position: relative; color: var(--text); padding: 0 0 24px; font-size: 12px; }
.smon .hd { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 12px 16px; position: sticky; top: 0; z-index: 2;
  background: var(--bg); color: var(--text); border-bottom: 1px solid var(--border); }
.smon .hd h2 { margin: 0 8px 0 0; font-size: 18px; font-weight: 600; }
.smon button, .smon input { background: var(--card); color: var(--text); border: 1px solid var(--border); border-radius: 9999px;
  padding: 4px 11px; font: inherit; font-size: 11px; cursor: pointer; }
.smon button.on { background: var(--accent, #7c3aed); color: var(--accent-fg, #fff); border-color: var(--accent, #7c3aed); }
.smon button.paused { background: var(--warn-subtle, rgba(245,158,11,.18)); border-color: #f59e0b; }
.smon .st { margin-left: auto; color: var(--muted); font-size: 11px; }
.smon .alert { margin: 10px 16px 0; padding: 8px 12px; border-radius: 6px; border: 1px solid var(--danger, #b91c1c);
  background: var(--danger-subtle, rgba(185,28,28,.12)); color: var(--text); }
.smon .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(128px, 1fr)); gap: 8px; padding: 12px 16px 0; }
.smon .tile { background: var(--card); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; }
.smon .tile .k { color: var(--muted); font-size: 11px; }
.smon .tile .v { font-size: 20px; font-weight: 600; font-variant-numeric: tabular-nums; }
.smon .tile .s { color: var(--muted); font-size: 10px; min-height: 13px; }
.smon .bar { height: 4px; background: var(--border); border-radius: 2px; margin-top: 4px; overflow: hidden; }
.smon .bar i { display: block; height: 100%; }
.smon .cores { display: flex; gap: 3px; padding: 12px 16px 0; height: 54px; }
.smon .cores div { flex: 1; background: var(--border); border-radius: 2px; position: relative; }
.smon .cores i { position: absolute; left: 0; right: 0; bottom: 0; border-radius: 2px; }
.smon .lbl { color: var(--muted); font-size: 10px; padding: 3px 16px 0; }
.smon .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(440px, 1fr)); gap: 10px; padding: 12px 16px 0; }
.smon .card { background: var(--card); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px 6px; }
.smon .card b { font-size: 13px; margin-right: 10px; }
.smon .lg span { margin-right: 10px; color: var(--muted); font-size: 11px; white-space: nowrap; }
.smon .lg i { display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 4px; vertical-align: -1px; }
.smon .lg em { font-style: normal; color: var(--text); font-variant-numeric: tabular-nums; }
.smon canvas { width: 100%; height: 160px; display: block; cursor: crosshair; }
.smon table { width: 100%; border-collapse: collapse; font-size: 12px; }
.smon th { text-align: left; color: var(--muted); font-weight: 500; padding: 4px 6px; border-bottom: 1px solid var(--border); }
.smon td { padding: 4px 6px; border-bottom: 1px solid var(--border); font-variant-numeric: tabular-nums; }
.smon td.cmd { color: var(--muted); max-width: 420px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.smon .empty { color: var(--muted); padding: 8px 6px; }
`

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
const fmt = (v, d = 1) => (v == null || isNaN(v) ? '–' : Number(v).toFixed(d))
const level = p => (p > 90 ? SERIES[1] : p > 70 ? SERIES[3] : SERIES[0])

function mount(root, api) {
  let range = 300, endAt = null, data = null, idx = {}, latest = {}, hoverT = null, lastHist = 0, stopped = false
  const cv = n => getComputedStyle(root).getPropertyValue(n).trim()

  root.innerHTML = `<style>${CSS}</style>
  <div class="hd"><h2>资源监控</h2><span class="rg"></span>
    <label style="color:var(--muted);font-size:11px">回看到 <input type="datetime-local" class="end" step="60"></label>
    <button class="live">实时</button><span class="st">连接中…</span></div>
  <div class="alerts"></div>
  <div class="tiles">${TILES.map((t, i) => `<div class="tile"><div class="k">${t[0]}</div><div class="v" data-v="${i}">–</div><div class="s" data-s="${i}"></div><div class="bar"><i data-b="${i}" style="width:0"></i></div></div>`).join('')}</div>
  <div class="cores"></div><div class="lbl">每个 CPU 核的利用率（实时）</div>
  <div class="grid charts">${CHARTS.map((c, ci) => `<div class="card"><div class="lg"><b>${c.t}</b>${c.s.map((s, i) =>
    `<span><i style="background:${SERIES[i]}"></i><span data-nm="${ci}_${i}">${s[1]}</span> <em data-lg="${ci}_${i}">–</em></span>`).join('')}</div><canvas data-c="${ci}"></canvas></div>`).join('')}</div>
  <div class="grid"><div class="card"><b>占 CPU 最多的进程（100% = 1 个核）</b><div class="tp"></div></div>
    <div class="card"><b>正在用 GPU 的进程（每 5 秒更新）</b><div class="gp"></div></div></div>
  <div class="grid" style="grid-template-columns:1fr"><div class="card"><b>任务记录（永久保留，点一行跳到那段曲线）</b><div class="rr"></div></div></div>
  <div class="lbl" style="padding-top:10px">曲线保留 24 小时，渲染记录永久保留。用 <code>sysmon-run "任务名" -- &lt;命令&gt;</code> 跑渲染、编码等长任务，开始和结束会自动标在图上，并记一条任务记录。</div>`
  const $ = s => root.querySelector(s)

  // 范围按钮
  const rg = $('.rg')
  RANGES.forEach(([n, s]) => {
    const b = document.createElement('button'); b.textContent = n; if (s === range) b.className = 'on'
    b.onclick = async () => { range = s; [...rg.children].forEach(x => (x.className = x === b ? 'on' : '')); await loadHistory(); drawAll() }
    rg.appendChild(b)
  })
  const liveBtn = $('.live'), endEl = $('.end')
  endEl.onchange = async () => {
    endAt = endEl.value ? Math.floor(new Date(endEl.value).getTime() / 1000) : null
    liveBtn.className = endAt ? 'live paused' : 'live'; liveBtn.textContent = endAt ? '回到实时' : '实时'
    await loadHistory(); drawAll()
  }
  liveBtn.onclick = async () => { endAt = null; endEl.value = ''; liveBtn.className = 'live'; liveBtn.textContent = '实时'; await loadHistory(); drawAll() }

  root.querySelectorAll('canvas').forEach(c => {
    c.addEventListener('mousemove', e => {
      if (!data) return
      const r = c.getBoundingClientRect(), L = 40, W = r.width - L - 8
      hoverT = data.start + (e.clientX - r.left - L) / W * (data.end - data.start); drawAll()
    })
    c.addEventListener('mouseleave', () => { hoverT = null; drawAll() })
  })

  function renderNames() {
    const lb = latest.disk_labels || {}
    const sub = t => t.replace('{d0}', lb.d0 || '系统盘').replace('{d1}', lb.d1 || '第二块盘').replace('{scratch}', latest.scratch_path || '临时盘（未挂载）')
    CHARTS.forEach((c, ci) => c.s.forEach((s, i) => { const e = root.querySelector(`[data-nm="${ci}_${i}"]`); if (e) e.textContent = sub(s[1]) }))
  }
  function renderLatest() {
    renderNames()
    TILES.forEach((t, i) => {
      const v = t[1](latest), lim = t[3](latest), freeTile = t[4]
      $(`[data-v="${i}"]`).textContent = fmt(v) + (t[2] ? ' ' + t[2] : '')
      let pct, sub = ''
      if (freeTile) { pct = lim == null ? 0 : 100 - lim; sub = lim == null ? '未挂载' : `剩 ${fmt(lim)}%` }
      else { pct = v == null || !lim ? 0 : Math.min(100, 100 * v / lim); if (t[2] === 'GB' || t[0] === '负载') sub = `上限 ${fmt(lim, 0)} ${t[2]}` }
      $(`[data-s="${i}"]`).textContent = sub
      const b = $(`[data-b="${i}"]`); b.style.width = pct + '%'; b.style.background = level(pct)
    })
    const cores = latest.cores || [], el = $('.cores')
    if (el.children.length !== cores.length) el.innerHTML = cores.map(() => '<div><i></i></div>').join('')
    cores.forEach((v, i) => { const b = el.children[i].firstChild; b.style.height = v + '%'; b.style.background = level(v); el.children[i].title = `CPU${i}：${v}%` })
    const al = latest.alerts || []
    $('.alerts').innerHTML = al.length ? `<div class="alert">⚠️ ${al.map(a => esc(a.text)).join('；')}</div>` : ''
    const tp = latest.top_procs || []
    $('.tp').innerHTML = tp.length ? `<table><tr><th>PID</th><th>进程</th><th>CPU</th><th>内存</th><th>命令行</th></tr>${tp.map(p =>
      `<tr><td>${p.pid}</td><td>${esc(p.name)}</td><td>${fmt(p.cpu)}%</td><td>${fmt(p.rss_gb, 2)} GB</td><td class="cmd" title="${esc(p.cmd)}">${esc(p.cmd)}</td></tr>`).join('')}</table>` : '<div class="empty">没有进程在占 CPU</div>'
    const gp = latest.gpu_procs || []
    $('.gp').innerHTML = gp.length ? `<table><tr><th>PID</th><th>进程</th><th>计算</th><th>编码</th><th>解码</th><th>显存</th><th>命令行</th></tr>${gp.map(p =>
      `<tr><td>${p.pid}</td><td>${esc(p.name)}</td><td>${fmt(p.sm, 0)}%</td><td>${fmt(p.enc, 0)}%</td><td>${fmt(p.dec, 0)}%</td><td>${fmt(p.vram_mb, 0)} MB</td><td class="cmd" title="${esc(p.cmd)}">${esc(p.cmd)}</td></tr>`).join('')}</table>` : '<div class="empty">没有进程在用 GPU</div>'
  }

  function pickRow(t) {
    const rows = data.rows; if (!rows.length) return null
    let lo = 0, hi = rows.length - 1
    while (lo < hi) { const m = (lo + hi) >> 1; if (rows[m][0] < t) lo = m + 1; else hi = m }
    if (lo > 0 && Math.abs(rows[lo - 1][0] - t) < Math.abs(rows[lo][0] - t)) lo--
    return rows[lo]
  }
  function tl(ts, full) {
    const d = new Date(ts * 1000), p = n => String(n).padStart(2, '0'), hm = `${p(d.getHours())}:${p(d.getMinutes())}`
    return full ? `${d.getMonth() + 1}/${d.getDate()} ${hm}:${p(d.getSeconds())}` : range <= 900 ? `${hm}:${p(d.getSeconds())}` : hm
  }

  function drawChart(ci) {
    const c = CHARTS[ci], el = root.querySelector(`[data-c="${ci}"]`)
    const dpr = window.devicePixelRatio || 1, w = el.clientWidth, h = el.clientHeight
    if (!w) return
    if (el.width !== Math.round(w * dpr)) { el.width = Math.round(w * dpr); el.height = Math.round(h * dpr) }
    const g = el.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h)
    if (!data) return
    const L = 40, R = 8, T = 6, B = 18, W = w - L - R, H = h - T - B, rows = data.rows, t0 = data.start, t1 = data.end
    let max = c.max || (c.maxKey && latest[c.maxKey]) || 0
    if (!c.max && !c.maxKey) { for (const r of rows) for (const s of c.s) { const v = r[idx[s[0]]]; if (v > max) max = v } max = max <= 0 ? 1 : max * 1.15 }
    const X = t => L + (t - t0) / (t1 - t0) * W, Y = v => T + H - Math.min(v, max) / max * H
    const muted = cv('--muted') || '#888', line = cv('--border') || '#333', text = cv('--text') || '#ddd'
    g.font = '10px sans-serif'; g.lineWidth = 1
    for (let i = 0; i <= 4; i++) {
      const y = T + H * i / 4, v = max * (1 - i / 4)
      g.strokeStyle = line; g.beginPath(); g.moveTo(L, y); g.lineTo(L + W, y); g.stroke()
      g.fillStyle = muted; g.textAlign = 'right'; g.fillText(v >= 10 ? v.toFixed(0) : v.toFixed(1), L - 4, y + 3)
    }
    g.textAlign = 'center'
    for (let i = 0; i <= 5; i++) { const t = t0 + (t1 - t0) * i / 5; g.fillText(tl(t), Math.min(Math.max(X(t), L + 22), L + W - 22), h - 4) }
    // 渲染标记：成对的 start/end 画成一段底色，单个标记画成虚线
    const ms = data.markers || [], open = {}
    g.save()
    for (const m of ms) {
      if (m.kind === 'start') { open[m.group || m.text] = m; continue }
      const s = m.kind === 'end' ? open[m.group || m.text] : null
      if (s) { delete open[m.group || m.text]; const a = Math.max(X(s.ts), L), b = Math.min(X(m.ts), L + W)
        if (b > a) { g.fillStyle = SERIES[4]; g.globalAlpha = 0.1; g.fillRect(a, T, b - a, H); g.globalAlpha = 1 } }
    }
    for (const k in open) { const s = open[k], a = Math.max(X(s.ts), L); if (a < L + W) { g.fillStyle = SERIES[4]; g.globalAlpha = 0.1; g.fillRect(a, T, L + W - a, H); g.globalAlpha = 1 } }
    g.setLineDash([3, 3]); g.strokeStyle = SERIES[4]; g.fillStyle = SERIES[4]; g.textAlign = 'left'
    for (const m of ms) {
      if (m.ts < t0 || m.ts > t1) continue
      const x = X(m.ts); g.beginPath(); g.moveTo(x, T); g.lineTo(x, T + H); g.stroke()
      if (ci === 0 || ci === 1) g.fillText(m.text, Math.min(x + 3, L + W - 60), T + 10)
    }
    g.restore()
    const gap = data.bucket * 3 + 1
    c.s.forEach((s, si) => {
      const k = idx[s[0]]; if (k == null) return
      g.strokeStyle = SERIES[si]; g.lineWidth = 1.5; g.beginPath(); let prev = null, first = null, last = null
      for (const r of rows) {
        const v = r[k]; if (v == null) { prev = null; continue }
        const x = X(r[0]), y = Y(v)
        if (prev == null || r[0] - prev > gap) g.moveTo(x, y); else g.lineTo(x, y)
        prev = r[0]; first = first ?? x; last = x
      }
      g.stroke()
      if (c.s.length === 1 && first != null) { g.lineTo(last, T + H); g.lineTo(first, T + H); g.globalAlpha = 0.12; g.fillStyle = SERIES[si]; g.fill(); g.globalAlpha = 1 }
    })
    const row = hoverT != null ? pickRow(hoverT) : rows[rows.length - 1]
    c.s.forEach((s, si) => { const v = row ? row[idx[s[0]]] : null; const e = root.querySelector(`[data-lg="${ci}_${si}"]`); if (e) e.textContent = fmt(v) + (c.u ? ' ' + c.u : '') })
    if (hoverT != null && row) {
      const x = X(row[0]); g.strokeStyle = text; g.globalAlpha = 0.5; g.beginPath(); g.moveTo(x, T); g.lineTo(x, T + H); g.stroke(); g.globalAlpha = 1
      g.fillStyle = text; g.textAlign = x > L + W - 100 ? 'right' : 'left'; g.fillText(tl(row[0], true), x + (g.textAlign === 'left' ? 4 : -4), T + H - 4)
    }
  }
  const drawAll = () => CHARTS.forEach((_, i) => drawChart(i))

  // 渲染记录：每 10 秒刷新一次
  let renders = [], lastRenders = 0
  const dur = s => (s >= 3600 ? `${Math.floor(s / 3600)} 时 ${Math.round((s % 3600) / 60)} 分` : s >= 60 ? `${Math.floor(s / 60)} 分 ${Math.round(s % 60)} 秒` : `${Math.round(s)} 秒`)
  const pair = (a, b, u = '%') => `${fmt(a, 0)} / ${fmt(b, 0)}${u}`
  function renderRenders() {
    const el = $('.rr')
    if (!renders.length) { el.innerHTML = '<div class="empty">还没有任务记录。用 sysmon-run 跑一次任务就会出现在这里。</div>'; return }
    el.innerHTML = `<table><tr><th>任务</th><th>开始</th><th>用时</th><th>结果</th><th>CPU 平均/峰值</th><th>GPU 计算 平均/峰值</th><th>NVENC 平均/峰值</th><th>显存峰值</th><th>内存峰值</th><th>第二块盘 读/写</th><th>系统盘 读/写</th></tr>${renders.map((r, i) => {
      const ok = r.code == null ? '–' : r.code === 0 ? '✅ 完成' : `❌ 退出码 ${r.code}`
      return `<tr data-r="${i}" style="cursor:pointer"><td>${esc(r.name)}</td><td>${tl(r.start, true)}</td><td>${dur(r.secs)}</td><td>${ok}</td>
        <td>${pair(r.cpu_avg, r.cpu_max)}</td><td>${pair(r.gpu_avg, r.gpu_max)}</td><td>${pair(r.enc_avg, r.enc_max)}</td>
        <td>${fmt(r.vram_max, 1)} GB</td><td>${fmt(r.mem_max, 1)} GB</td><td>${fmt(r.d1_read_gb, 1)} / ${fmt(r.d1_write_gb, 1)} GB</td><td>${fmt(r.d0_read_gb, 1)} / ${fmt(r.d0_write_gb, 1)} GB</td></tr>`
    }).join('')}</table>`
    el.querySelectorAll('tr[data-r]').forEach(tr => tr.onclick = async () => {
      const r = renders[+tr.dataset.r], span = r.end - r.start
      if (Date.now() / 1000 - r.start > 86400) { $('.st').textContent = '这段曲线已超过保留时间，被清理了；任务记录里的统计还在'; return }
      const pick = RANGES.find(([, s]) => s >= span * 1.2) || RANGES[RANGES.length - 1]
      range = pick[1]; [...rg.children].forEach(x => (x.className = x.textContent === pick[0] ? 'on' : ''))
      endAt = Math.ceil(r.end + (range - span) / 2); endEl.value = ''
      liveBtn.className = 'live paused'; liveBtn.textContent = '回到实时'
      await loadHistory(); drawAll(); root.scrollTop = 0; root.scrollIntoView({ block: 'start' })
    })
  }
  async function loadRenders() {
    try { renders = (await api.get('/api/apps/sysmon/renders')).renders || []; renderRenders() } catch (e) { $('.rr').innerHTML = `<div class="empty">读不到渲染记录：${esc(e && e.message)}</div>` }
    lastRenders = Date.now()
  }

  async function loadHistory() {
    const d = await api.get(`/api/apps/sysmon/history?range=${range}` + (endAt ? `&end=${endAt}` : ''))
    data = d; idx = {}; d.cols.forEach((c, i) => (idx[c] = i)); lastHist = Date.now()
  }
  async function tick() {
    if (stopped) return
    try {
      latest = await api.get('/api/apps/sysmon/latest')
      if (latest.missing) { $('.st').textContent = `还没有数据：采集服务 kirocrew-sysmon.service 没在运行（应用读的数据目录：${latest.data_dir || '?'}）`; return }
      renderLatest()
      if (Date.now() - lastRenders > 10000) loadRenders()
      if (!endAt) {
        const bucket = data ? data.bucket : 1
        if (!data || (bucket > 1 && Date.now() - lastHist > Math.max(2000, bucket * 1000)) || Date.now() - lastHist > 60000) await loadHistory()
        else if (bucket === 1 && latest.ts > (data.rows.length ? data.rows[data.rows.length - 1][0] : 0)) {
          data.rows.push(data.cols.map(c => (c === 'ts' ? latest.ts : latest[c] ?? null)))
          data.end = latest.ts; data.start = latest.ts - range
          while (data.rows.length && data.rows[0][0] <= data.start) data.rows.shift()
        }
      }
      drawAll()
      $('.st').textContent = endAt ? `回看中 · 每个点 ${data.bucket} 秒`
        : `最新 ${tl(latest.ts, true)}${latest.age > 5 ? `（${Math.round(latest.age)} 秒前，采集服务可能停了）` : ''} · 每个点 ${data ? data.bucket : 1} 秒`
    } catch (e) { $('.st').textContent = '读不到数据：' + (e && e.message ? e.message : e) }
  }
  const onResize = () => drawAll()
  window.addEventListener('resize', onResize)
  tick()
  const timer = setInterval(tick, 1000)
  return () => { stopped = true; clearInterval(timer); window.removeEventListener('resize', onResize) }
}

export default function SysMon() {
  const ref = useRef(null)
  const api = useAppApi()
  useEffect(() => mount(ref.current, api), [api])
  return _jsx('div', { ref, className: 'smon' })
}
