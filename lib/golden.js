/* Escena "hora dorada" de primavera/verano para el fondo del calendario.
   Canvas 2D, sin librerías. Sprites prerenderizados (pétalos y bokeh con desenfoque real vía shadowBlur,
   que funciona en Safari), brisa orgánica con suma de senos, rayos de sol diagonales y destellos de lente.
   Uso: const g = GoldenScene(canvas, {palette:'sakura'|'summer'}); g.frame(dt) en cada cuadro; g.still() para un cuadro fijo. */
(function (root) {
  const PAL = {
    sakura: { sky: ['#1E1426', '#4A2632', '#8A4A3A', '#C98B4E'], sun: '#FFE2B0', petal: ['#FFD3E1', '#FFC1D5', '#FFE6EE', '#F7A9C3'], bokeh: ['#FFD08A', '#FFB6C8', '#FFE7B8', '#F59E7A'] },
    summer: { sky: ['#14182A', '#3A2A3A', '#8C4F2E', '#D9913F'], sun: '#FFE6A8', petal: ['#FFE9A8', '#FFD27A', '#FFF3CF', '#F6B860'], bokeh: ['#FFD27A', '#FFB257', '#FFF0C2', '#FF9A5C'] }
  };
  const SP = {}; // caché de sprites por color y desenfoque
  function sprite(key, size, blur, draw) {
    const k = key + '|' + size + '|' + blur;
    if (SP[k]) return SP[k];
    const pad = Math.ceil(blur * 2.5) + 2, W = size + pad * 2, c = document.createElement('canvas');
    c.width = c.height = W;
    const g = c.getContext('2d');
    if (blur > 0) { g.shadowColor = 'black'; g.shadowBlur = blur; g.shadowOffsetX = W * 4; g.translate(-W * 4, 0); g.shadowColor = draw.color; }
    g.translate(W / 2, W / 2); draw(g, size);
    return (SP[k] = c);
  }
  function petalShape(color) {
    const f = (g, s) => {
      const r = s / 2, gr = g.createLinearGradient(-r, 0, r, 0);
      gr.addColorStop(0, color); gr.addColorStop(.6, color); gr.addColorStop(1, '#FFFFFF');
      g.fillStyle = gr; g.beginPath();
      g.moveTo(0, -r);
      g.bezierCurveTo(r * .95, -r * .55, r * .8, r * .55, 0, r);
      g.bezierCurveTo(-r * .8, r * .55, -r * .95, -r * .55, 0, -r);
      g.fill();
      g.fillStyle = 'rgba(255,255,255,.35)'; g.beginPath(); g.moveTo(0, -r * .9); g.quadraticCurveTo(r * .12, 0, 0, r * .85); g.quadraticCurveTo(-r * .05, 0, 0, -r * .9); g.fill();
    };
    f.color = color; return f;
  }
  function bokehShape(color) {
    const f = (g, s) => {
      const r = s / 2, gr = g.createRadialGradient(0, 0, 0, 0, 0, r);
      gr.addColorStop(0, color + 'AA'); gr.addColorStop(.7, color + '66'); gr.addColorStop(.93, color + '88'); gr.addColorStop(1, color + '00');
      g.fillStyle = gr; g.beginPath(); g.arc(0, 0, r, 0, 6.2832); g.fill();
    };
    f.color = color; return f;
  }
  const rnd = (a, b) => a + Math.random() * (b - a), pick = a => a[Math.floor(Math.random() * a.length)];

  root.GoldenScene = function (cv, opt) {
    opt = opt || {};
    const P = PAL[opt.palette] || PAL.sakura, ctx = cv.getContext('2d');
    let W = 0, H = 0, dpr = 1, T = Math.random() * 100, petals = [], dust = [], bok = [];
    function size() {
      dpr = Math.min(2, root.devicePixelRatio || 1);
      const w = cv.clientWidth, h = cv.clientHeight;
      if (!w || !h) return false;
      if (w === W && h === H) return true;
      W = w; H = h; cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      const area = W * H / 100000; // escala la cantidad con el tamaño
      petals = []; dust = []; bok = [];
      for (let i = 0; i < Math.round(10 + 9 * area); i++) petals.push(newPetal(true));
      for (let i = 0; i < Math.round(26 + 22 * area); i++) dust.push({ x: rnd(0, W), y: rnd(0, H), z: rnd(.3, 1), ph: rnd(0, 6.28), sp: rnd(.4, 1.2) });
      for (let i = 0; i < 9; i++) bok.push({ x: rnd(0, W), y: rnd(0, H * .85), s: rnd(26, 70), c: pick(P.bokeh), ph: rnd(0, 6.28), v: rnd(.15, .45), b: Math.round(rnd(4, 10)) });
      return true;
    }
    function newPetal(anywhere) {
      const z = Math.pow(Math.random(), 1.6); // la mayoría lejos, pocos cerca
      const lvl = z > .82 ? 2 : z > .45 ? 0 : 1; // cerca: desenfocado grande; medio: nítido; lejos: algo desenfocado
      const sz = Math.round(lvl === 2 ? rnd(22, 30) : lvl === 0 ? rnd(11, 16) : rnd(6, 9));
      const blur = lvl === 2 ? 7 : lvl === 0 ? 0 : 1.5;
      return { x: anywhere ? rnd(-20, W + 20) : rnd(-40, W * .6), y: anywhere ? rnd(-20, H) : rnd(-60, -20), z, sz, blur, img: sprite('p' + pick(P.petal), sz, blur, petalShape(pick(P.petal))),
        rot: rnd(0, 6.28), vr: rnd(-1.2, 1.2), flip: rnd(0, 6.28), vf: rnd(1.2, 2.6), fall: rnd(10, 18) * (.5 + z), sway: rnd(.6, 1.4), ph: rnd(0, 6.28), a: lvl === 2 ? .55 : lvl === 0 ? .95 : .7 };
    }
    // brisa orgánica: suma de senos lentos, con ráfagas suaves
    const wind = t => 14 + 10 * Math.sin(t * .23) + 6 * Math.sin(t * .61 + 1.3) + 4 * Math.sin(t * 1.7 + .4);

    function draw(dt) {
      if (!size()) return;
      T += dt;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      // cielo de hora dorada (oscuro arriba para que el texto se lea; cálido abajo)
      const sky = ctx.createLinearGradient(0, 0, W * .35, H);
      sky.addColorStop(0, P.sky[0]); sky.addColorStop(.45, P.sky[1]); sky.addColorStop(.8, P.sky[2]); sky.addColorStop(1, P.sky[3]);
      ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1; ctx.fillStyle = sky; ctx.fillRect(0, 0, W, H);
      const sx = W * .92, sy = -H * .06; // sol fuera de cuadro, arriba a la derecha
      ctx.globalCompositeOperation = 'lighter';
      // halo del sol
      let g = ctx.createRadialGradient(sx, sy, 0, sx, sy, Math.max(W, H) * .75);
      g.addColorStop(0, P.sun + '66'); g.addColorStop(.25, P.sun + '22'); g.addColorStop(1, P.sun + '00');
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
      // rayos diagonales que respiran despacio
      ctx.save(); ctx.translate(sx, sy);
      const L = Math.hypot(W, H) * 1.3;
      for (let i = 0; i < 7; i++) {
        const ang = 2.05 + i * .085 + Math.sin(T * .07 + i) * .02, wdt = 18 + 26 * ((i * 37) % 5) / 5;
        const al = (.04 + .035 * Math.sin(T * (.25 + i * .05) + i * 1.7));
        ctx.rotate(0); const lg = ctx.createLinearGradient(0, 0, Math.cos(ang) * L, Math.sin(ang) * L);
        lg.addColorStop(0, `rgba(255,226,170,${al * 1.6})`); lg.addColorStop(.6, `rgba(255,214,150,${al})`); lg.addColorStop(1, 'rgba(255,210,140,0)');
        ctx.fillStyle = lg; ctx.beginPath(); ctx.moveTo(0, 0);
        const px = -Math.sin(ang) * wdt, py = Math.cos(ang) * wdt;
        ctx.lineTo(Math.cos(ang) * L + px * 6, Math.sin(ang) * L + py * 6); ctx.lineTo(Math.cos(ang) * L - px * 6, Math.sin(ang) * L - py * 6); ctx.closePath(); ctx.fill();
      }
      ctx.restore();
      // bokeh de fondo (luces fuera de foco)
      for (const b of bok) {
        b.x += (wind(T) * .08 + Math.sin(T * .2 + b.ph) * 2) * dt; b.y += Math.sin(T * .15 + b.ph) * 2 * dt;
        if (b.x > W + b.s) b.x = -b.s;
        ctx.globalAlpha = .22 + .14 * Math.sin(T * b.v + b.ph);
        const im = sprite('b' + b.c, Math.round(b.s), b.b, bokehShape(b.c)); ctx.drawImage(im, b.x - im.width / 2, b.y - im.height / 2);
      }
      // destellos de lente sobre la línea sol → centro
      const cx = W * .5, cy = H * .55, fl = [[.35, 10, .10], [.55, 22, .06], [.72, 6, .14], [1.15, 34, .05], [1.4, 12, .08]];
      for (const [k, r, a] of fl) {
        const x = sx + (cx - sx) * k, y = sy + (cy - sy) * k, rr = r * (W / 400);
        ctx.globalAlpha = a * (.8 + .2 * Math.sin(T * .6 + k * 5));
        const fg = ctx.createRadialGradient(x, y, 0, x, y, rr); fg.addColorStop(0, '#FFF1D0'); fg.addColorStop(.7, '#FFD49A55'); fg.addColorStop(1, '#FFD49A00');
        ctx.fillStyle = fg; ctx.beginPath(); ctx.arc(x, y, rr, 0, 6.2832); ctx.fill();
      }
      // polvo iluminado: brilla más dentro de la zona de luz (cerca de la diagonal del sol)
      for (const d of dust) {
        d.x += (wind(T) * .25 * d.z + Math.sin(T * .9 + d.ph) * 4) * dt; d.y += (Math.cos(T * .7 + d.ph) * 3 - 1.5 * d.sp) * dt;
        if (d.x > W + 4) d.x = -4; if (d.y < -4) d.y = H + 4; if (d.y > H + 4) d.y = -4;
        const lit = Math.max(0, 1 - Math.abs((d.x - sx) * .55 + (d.y - sy) * .84 - 0) / (W * 1.1)) ;
        ctx.globalAlpha = (.15 + .65 * lit) * (.5 + .5 * Math.sin(T * 2.2 * d.sp + d.ph));
        const r = .6 + 1.4 * d.z; ctx.fillStyle = '#FFF4DA'; ctx.beginPath(); ctx.arc(d.x, d.y, r, 0, 6.2832); ctx.fill();
      }
      // pétalos: lejos → cerca (los cercanos, grandes y desenfocados, quedan encima)
      ctx.globalCompositeOperation = 'source-over';
      petals.sort((a, b) => a.z - b.z);
      const wv = wind(T);
      for (let i = 0; i < petals.length; i++) {
        const p = petals[i];
        p.x += (wv * (.5 + p.z) + Math.sin(T * p.sway + p.ph) * 18 * p.z) * dt;
        p.y += (p.fall + Math.cos(T * p.sway * 1.3 + p.ph) * 6) * dt;
        p.rot += p.vr * dt; p.flip += p.vf * dt;
        if (p.y > H + 40 || p.x > W + 50) { petals[i] = newPetal(false); continue; }
        const sc = Math.cos(p.flip); // giro 3D: el pétalo se "voltea"
        ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.rot); ctx.scale(1, .25 + .75 * Math.abs(sc));
        ctx.globalAlpha = p.a * (sc < 0 ? .82 : 1);
        ctx.drawImage(p.img, -p.img.width / 2, -p.img.height / 2); ctx.restore();
      }
      // velo suave para legibilidad: oscurece un poco el centro donde van los números
      ctx.globalAlpha = 1;
      const v = ctx.createRadialGradient(W * .45, H * .6, 0, W * .45, H * .6, Math.max(W, H) * .7);
      v.addColorStop(0, 'rgba(10,6,12,.32)'); v.addColorStop(1, 'rgba(10,6,12,0)');
      ctx.fillStyle = v; ctx.fillRect(0, 0, W, H);
    }
    return { frame: dt => draw(Math.min(.05, dt)), still: () => { draw(0); } };
  };
})(typeof window !== 'undefined' ? window : this);
