(() => {
  const cv = document.getElementById('charCanvas');
  if (!cv) return;
  const ctx = cv.getContext('2d');
  const slA = document.getElementById('slA');
  const sl2B = document.getElementById('sl2B');
  const slC = document.getElementById('slC');
  let preset = 'wave';
  let hpt = null;
  let lastW = 0;
  let lastH = 0;
  const fmt = n => (Number.isInteger(n) ? String(n) : n.toFixed(1));

  function getABC(x, y) {
    if (preset === 'tricomi') return { a: y, b: 0, c: 1 };
    if (preset === 'lqr') return { a: 1, b: 2 * x, c: 4 * x * x - 1 };
    return { a: +slA.value, b: +sl2B.value / 2, c: +slC.value };
  }

  function drawCanvas() {
    const W = cv.clientWidth || 420;
    const H = cv.clientHeight || 230;
    if (!W || !H) return;
    lastW = W;
    lastH = H;
    const dpr = window.devicePixelRatio || 1;
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {
      cv.width = Math.round(W * dpr);
      cv.height = Math.round(H * dpr);
    }
    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, W, H);
    const xmin = -2.4, xmax = 2.4, ymin = -1.5, ymax = 1.5;
    const tx = x => ((x - xmin) / (xmax - xmin)) * W;
    const ty = y => H - ((y - ymin) / (ymax - ymin)) * H;

    ctx.strokeStyle = '#ece9e1';
    ctx.lineWidth = 1;
    for (let gx = -2; gx <= 2; gx++) { ctx.beginPath(); ctx.moveTo(tx(gx), 0); ctx.lineTo(tx(gx), H); ctx.stroke(); }
    for (let gy = -1; gy <= 1; gy++) { ctx.beginPath(); ctx.moveTo(0, ty(gy)); ctx.lineTo(W, ty(gy)); ctx.stroke(); }
    ctx.strokeStyle = '#c8c3b8';
    ctx.lineWidth = 1.1;
    ctx.beginPath(); ctx.moveTo(0, ty(0)); ctx.lineTo(W, ty(0)); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(tx(0), 0); ctx.lineTo(tx(0), H); ctx.stroke();

    if (preset === 'tricomi') {
      ctx.strokeStyle = '#945908';
      ctx.lineWidth = 1.6;
      ctx.setLineDash([5, 4]);
      ctx.beginPath(); ctx.moveTo(0, ty(0)); ctx.lineTo(W, ty(0)); ctx.stroke();
      ctx.setLineDash([]);
      for (let C = -2.1; C <= 2.11; C += 0.6) {
        [1, -1].forEach((s, i) => {
          ctx.strokeStyle = i === 0 ? 'rgba(86,61,156,.72)' : 'rgba(28,101,150,.72)';
          ctx.lineWidth = 1.4;
          ctx.beginPath();
          for (let k = 0; k <= 50; k++) {
            const y = -1.5 * (k / 50);
            const x = C + s * (2 / 3) * Math.pow(-y, 1.5);
            if (k === 0) ctx.moveTo(tx(x), ty(y)); else ctx.lineTo(tx(x), ty(y));
          }
          ctx.stroke();
        });
      }
    } else if (preset === 'lqr') {
      for (let C = -2.8; C <= 1.81; C += 0.65) {
        [1, -1].forEach((s, i) => {
          ctx.strokeStyle = i === 0 ? 'rgba(86,61,156,.55)' : 'rgba(28,101,150,.55)';
          ctx.lineWidth = 1.25;
          ctx.beginPath();
          for (let k = 0; k <= 70; k++) {
            const x = xmin + (xmax - xmin) * (k / 70);
            const y = x * x + s * x + C;
            if (k === 0) ctx.moveTo(tx(x), ty(y)); else ctx.lineTo(tx(x), ty(y));
          }
          ctx.stroke();
        });
      }
      ctx.strokeStyle = '#186f46';
      ctx.lineWidth = 2.1;
      ctx.setLineDash([6, 4]);
      ctx.beginPath();
      for (let k = 0; k <= 80; k++) {
        const x = xmin + (xmax - xmin) * (k / 80);
        if (k === 0) ctx.moveTo(tx(x), ty(x * x)); else ctx.lineTo(tx(x), ty(x * x));
      }
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      const a = +slA.value, b = +sl2B.value / 2, c = +slC.value, d = b * b - a * c;
      const fam = (dx, dy, col, w) => {
        const L = Math.hypot(dx, dy);
        if (L < 1e-6) return;
        const ux = dx / L, uy = dy / L, nx = -uy, ny = ux;
        ctx.strokeStyle = col;
        ctx.lineWidth = w;
        for (let k = -6; k <= 6; k++) {
          const x0 = nx * k * 0.5, y0 = ny * k * 0.5;
          ctx.beginPath();
          ctx.moveTo(tx(x0 - ux * 6), ty(y0 - uy * 6));
          ctx.lineTo(tx(x0 + ux * 6), ty(y0 + uy * 6));
          ctx.stroke();
        }
      };
      if (d > 1e-6) {
        const sq = Math.sqrt(d);
        const v1 = Math.abs(a) > 1e-6 ? [a, b + sq] : [0, 1];
        const v2 = Math.abs(a) > 1e-6 ? [a, b - sq] : [2 * b, c];
        fam(v1[0], v1[1], 'rgba(86,61,156,.72)', 1.4);
        fam(v2[0], v2[1], 'rgba(28,101,150,.72)', 1.4);
      } else if (Math.abs(d) <= 1e-6 && (Math.abs(a) + Math.abs(b) + Math.abs(c) > 1e-6)) {
        const v = Math.abs(a) > 1e-6 ? [a, b] : [0, 1];
        fam(v[0], v[1], 'rgba(148,89,8,.76)', 1.65);
      } else if (d < -1e-6) {
        const sgn = a > 0 ? 1 : -1, A = a * sgn, B = b * sgn, C = c * sgn;
        ctx.strokeStyle = 'rgba(15,118,110,.45)';
        ctx.lineWidth = 1.3;
        for (let R = 0.34; R <= 1.6; R += 0.34) {
          ctx.beginPath();
          for (let i = 0; i <= 80; i++) {
            const th = (i / 80) * Math.PI * 2;
            const q = A * Math.cos(th) ** 2 + 2 * B * Math.cos(th) * Math.sin(th) + C * Math.sin(th) ** 2;
            const r = R / Math.sqrt(Math.max(q, 0.05));
            const px = r * Math.cos(th), py = r * Math.sin(th);
            if (i === 0) ctx.moveTo(tx(px), ty(py)); else ctx.lineTo(tx(px), ty(py));
          }
          ctx.closePath();
          ctx.stroke();
        }
      }
    }

    if (hpt) {
      const { x, y } = hpt;
      const { a, b, c } = getABC(x, y);
      const d = b * b - a * c;
      ctx.fillStyle = '#1e232b';
      ctx.beginPath(); ctx.arc(tx(x), ty(y), 3.4, 0, Math.PI * 2); ctx.fill();
      if (d >= -1e-6 && (Math.abs(a) + Math.abs(b) + Math.abs(c) > 1e-6)) {
        const sq = Math.sqrt(Math.max(0, d));
        const dirs = Math.abs(a) > 1e-6 ? (d > 1e-6 ? [[a, b + sq], [a, b - sq]] : [[a, b]]) : (d > 1e-6 ? [[0, 1], [2 * b, c]] : [[0, 1]]);
        const cols = d > 1e-6 ? ['#563d9c', '#1c6596'] : ['#945908'];
        dirs.forEach((v, i) => {
          const L = Math.hypot(v[0], v[1]) || 1;
          const ux = v[0] / L, uy = v[1] / L;
          ctx.strokeStyle = cols[i];
          ctx.lineWidth = 2.2;
          ctx.beginPath();
          ctx.moveTo(tx(x - ux * 0.32), ty(y - uy * 0.32));
          ctx.lineTo(tx(x + ux * 0.32), ty(y + uy * 0.32));
          ctx.stroke();
        });
      }
      document.getElementById('figHud').textContent = `(${x.toFixed(1)}, ${y.toFixed(1)})  Δ=${d.toFixed(2)}`;
    }
    ctx.restore();
  }

  function updateFig() {
    const sw = document.getElementById('slWrap');
    const eq = document.getElementById('figEq');
    const note = document.getElementById('figNote');
    const leg = document.getElementById('figLeg');
    if (preset === 'tricomi') {
      sw.classList.add('sl-dim');
      eq.innerHTML = `<span class="ca">y</span> u<sub>xx</sub> + <span class="cc">1</span>·u<sub>yy</sub> = 0`;
      note.textContent = 'Δ = −y：上半平面椭圆无实特征线，y = 0 退化线，下半平面双曲尖点。';
      leg.textContent = '虚线 y = 0 · 下半平面双曲特征族';
    } else if (preset === 'lqr') {
      sw.classList.add('sl-dim');
      eq.innerHTML = `u<sub>xx</sub> + <span class="cb">4x</span>u<sub>xy</sub> + <span class="cc">(4x²−1)</span>u<sub>yy</sub> + 2u<sub>y</sub> = x²−y`;
      note.textContent = 'Δ ≡ 1 恒双曲；两族抛物线以初值曲线 y = x²（绿虚线）为对称轴。';
      leg.textContent = '紫/蓝：特征抛物线 · 绿虚线：初值 y = x²';
    } else {
      sw.classList.remove('sl-dim');
      const a = +slA.value, b2 = +sl2B.value, b = b2 / 2, c = +slC.value, d = b * b - a * c;
      document.getElementById('valA').textContent = fmt(a);
      document.getElementById('val2B').textContent = fmt(b2);
      document.getElementById('valC').textContent = fmt(c);
      const s2b = b2 >= 0 ? `+ ${fmt(b2)}` : `− ${fmt(Math.abs(b2))}`;
      const sc = c >= 0 ? `+ ${fmt(c)}` : `− ${fmt(Math.abs(c))}`;
      eq.innerHTML = `<span class="ca">${fmt(a)}</span>u<sub>xx</sub> <span class="cb">${s2b}</span>u<sub>xy</sub> <span class="cc">${sc}</span>u<sub>yy</sub> = 0`;
      const ds = d.toFixed(2).replace(/\.00$/, '');
      note.textContent = d > 1e-6 ? `Δ = ${ds} > 0（双曲型）：两族相交实特征线。`
        : Math.abs(d) <= 1e-6 ? 'Δ = 0（抛物型）：合并为单一平行特征族。'
        : `Δ = ${ds} < 0（椭圆型）：无实特征线。`;
      leg.textContent = d > 1e-6 ? '紫/蓝：两族特征线' : Math.abs(d) <= 1e-6 ? '琥珀色：重特征族' : '青绿：无实特征线';
    }
    drawCanvas();
  }

  const defaultHudText = () =>
    window.matchMedia && window.matchMedia('(any-pointer: coarse)').matches
      ? '点按或拖动查看局部切向'
      : '移入查看局部切向';
  const hudEl = document.getElementById('figHud');
  if (hudEl) hudEl.textContent = defaultHudText();

  function updateProbeFromClient(clientX, clientY) {
    const r = cv.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const cx = Math.max(0, Math.min(r.width, clientX - r.left));
    const cy = Math.max(0, Math.min(r.height, clientY - r.top));
    hpt = { x: -2.4 + (cx / r.width) * 4.8, y: 1.5 - (cy / r.height) * 3.0 };
    drawCanvas();
  }
  cv.addEventListener('pointerdown', e => {
    if (!e.isPrimary) return;
    if (e.pointerType === 'mouse' && cv.setPointerCapture) {
      try { cv.setPointerCapture(e.pointerId); } catch (_) {}
    }
    updateProbeFromClient(e.clientX, e.clientY);
  });
  cv.addEventListener('pointermove', e => {
    if (!e.isPrimary) return;
    if (e.pointerType === 'mouse' || e.buttons > 0 || e.pressure > 0) {
      updateProbeFromClient(e.clientX, e.clientY);
    }
  });
  cv.addEventListener('pointerleave', e => {
    if (e.pointerType === 'mouse') {
      hpt = null;
      if (hudEl) hudEl.textContent = defaultHudText();
      drawCanvas();
    }
  });
  const root = document.getElementById('figFold') || document;
  root.querySelectorAll('.pbtn').forEach(b => b.addEventListener('click', () => {
    preset = b.dataset.p;
    root.querySelectorAll('.pbtn').forEach(x => x.classList.toggle('active', x === b));
    if (preset === 'wave') { slA.value = 1; sl2B.value = 0; slC.value = -1; }
    if (preset === 'par') { slA.value = 1; sl2B.value = 2; slC.value = 1; }
    if (preset === 'ell') { slA.value = 1; sl2B.value = 0; slC.value = 1; }
    updateFig();
  }));
  [slA, sl2B, slC].forEach(el => el.addEventListener('input', () => {
    preset = 'custom';
    root.querySelectorAll('.pbtn').forEach(x => x.classList.remove('active'));
    updateFig();
  }));

  if (window.v3Hooks) {
    window.v3Hooks.onMode.push((_m, r) => { if (r >= 2) requestAnimationFrame(updateFig); });
    window.v3Hooks.onFold.push((fold, open) => { if (fold.id === 'figFold' && open) requestAnimationFrame(updateFig); });
  }
  window.addEventListener('resize', () => {
    if (window.visualViewport && window.visualViewport.scale > 1.02) return;
    if (cv.clientWidth === lastW && cv.clientHeight === lastH) return;
    drawCanvas();
  }, { passive: true });
  updateFig();
})();
