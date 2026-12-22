// 可选：检查无头 Chrome 在这台机器上到底用哪个渲染器（是不是真的用上了 GPU）。
// 在 Linux 服务器上，无头 Chrome 默认常常落在 SwiftShader（CPU 模拟的软件渲染），
// 只有 --use-angle=vulkan 之类的参数才会用上 NVIDIA 显卡。渲染网页动画 / 视频前值得先查一次。
//
// 用法（在装了 playwright 或 playwright-core 的项目目录里运行）：
//   node /path/to/kirocrew-sysmon/extras/gpu-check/chrome-gpu-check.mjs
// 输出示例：
//   default      ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device ...), SwiftShader driver)   ← CPU 软件渲染
//   vulkan       ANGLE (NVIDIA, Vulkan 1.4.x (NVIDIA Tesla T4 ...), NVIDIA)                  ← 用上了 GPU
import { createRequire } from 'module';
const require = createRequire(process.cwd() + '/');
let chromium;
for (const m of ['playwright', 'playwright-core']) { try { ({ chromium } = require(m)); break; } catch {} }
if (!chromium) { console.error('当前目录找不到 playwright / playwright-core。请在装了它的项目目录里运行。'); process.exit(2); }

const base = ['--enable-gpu', '--ignore-gpu-blocklist'];
for (const angle of ['default', 'gl', 'vulkan', 'swiftshader']) {
  let b;
  try {
    b = await chromium.launch({ args: angle === 'default' ? base : [...base, `--use-angle=${angle}`] });
    const p = await b.newPage();
    const r = await p.evaluate(() => {
      const c = document.createElement('canvas'), g = c.getContext('webgl2') || c.getContext('webgl');
      if (!g) return '没有 WebGL';
      const e = g.getExtension('WEBGL_debug_renderer_info');
      return e ? g.getParameter(e.UNMASKED_RENDERER_WEBGL) : '读不到渲染器名字';
    });
    const hw = /swiftshader|llvmpipe|software/i.test(r) ? '← CPU 软件渲染' : /nvidia|amd|radeon|intel|apple/i.test(r) ? '← 硬件 GPU' : '';
    console.log(angle.padEnd(12), r, hw);
  } catch (e) {
    console.log(angle.padEnd(12), '启动失败：', String(e.message || e).split('\n')[0]);
  } finally { await b?.close(); }
}
