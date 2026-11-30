/* Cabecera animada: paisaje del escenario con el cielo a la hora de Madrid.
   Es decoración: no muestra ningún dato del juego. */
(function (root) {
  'use strict';

  const L = (a, b, t) => a + (b - a) * t;
  const LC = (a, b, t) => a.map((v, i) => L(v, b[i], t));
  const rgb = (c, a) => `rgba(${c.map(Math.round).join(',')},${a == null ? 1 : a})`;

  const ESCENAS = {
    marte: {
      noche: { top: [11, 8, 22], hor: [38, 22, 40], luz: 0.32, estrellas: 1 },
      // En Marte el atardecer es azul alrededor del sol.
      alba: { top: [44, 36, 70], hor: [118, 158, 196], luz: 0.6, estrellas: 0.15 },
      dia: { top: [170, 116, 82], hor: [234, 192, 142], luz: 1, estrellas: 0 },
      halo: [[255, 236, 200], [170, 214, 255]],
      tierra: [[132, 64, 44], [104, 46, 32], [70, 32, 26]],
      polvo: [240, 200, 160],
      lunas: 2,
      base: 'cupula',
    },
    aldea: {
      noche: { top: [8, 12, 30], hor: [30, 42, 72], luz: 0.3, estrellas: 1 },
      alba: { top: [70, 76, 128], hor: [242, 156, 96], luz: 0.65, estrellas: 0.1 },
      dia: { top: [88, 148, 214], hor: [196, 224, 240], luz: 1, estrellas: 0 },
      halo: [[255, 248, 220], [255, 190, 120]],
      tierra: [[110, 140, 76], [84, 114, 60], [58, 84, 46]],
      polvo: [255, 240, 190],
      lunas: 1,
      base: 'casas',
    },
  };

  function crear(canvas, hora) {
    const ctx = canvas.getContext('2d');
    const reducido = root.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let W = 0, H = 0, dpr = 1;
    let esc = ESCENAS.marte;
    let forzada = null;

    let semilla = 7;
    const rnd = () => (semilla = (semilla * 16807) % 2147483647) / 2147483647;
    const estrellas = Array.from({ length: 70 }, () => ({ x: rnd(), y: rnd() * 0.6, s: rnd() * 1.2 + 0.3, p: rnd() * 6 }));
    const polvo = Array.from({ length: 46 }, () => ({ x: rnd(), y: 0.35 + rnd() * 0.65, v: 0.00025 + rnd() * 0.0006, s: rnd() * 1.6 + 0.4, a: rnd() * 0.35 + 0.1 }));
    const cresta = (base, amp, f) => {
      const ph = [rnd() * 6, rnd() * 6, rnd() * 6];
      return (x) => base + amp * (Math.sin(x * f + ph[0]) * 0.5 + Math.sin(x * f * 2.3 + ph[1]) * 0.3 + Math.sin(x * f * 5.1 + ph[2]) * 0.15);
    };
    const crestas = [cresta(0.6, 0.1, 5), cresta(0.73, 0.07, 7), cresta(0.86, 0.04, 11)];

    function medir() {
      const r = canvas.getBoundingClientRect();
      dpr = Math.min(2, root.devicePixelRatio || 1);
      W = canvas.width = Math.max(1, Math.round(r.width * dpr));
      H = canvas.height = Math.max(1, Math.round(r.height * dpr));
      if (reducido) pintar(0);
    }
    new ResizeObserver(medir).observe(canvas);

    function cielo(h) {
      h = ((h % 24) + 24) % 24;
      const kf = [[0, esc.noche], [5, esc.noche], [6.4, esc.alba], [8, esc.dia], [17, esc.dia], [18.6, esc.alba], [20, esc.noche], [24, esc.noche]];
      for (let i = 0; i < kf.length - 1; i++) {
        const [a, A] = kf[i], [b, B] = kf[i + 1];
        if (h >= a && h <= b) {
          const t = (h - a) / (b - a);
          return { top: LC(A.top, B.top, t), hor: LC(A.hor, B.hor, t), luz: L(A.luz, B.luz, t), estrellas: L(A.estrellas, B.estrellas, t) };
        }
      }
      return esc.noche;
    }

    function pintar(ts) {
      if (!W) return;
      const h = forzada != null ? forzada : hora();
      const k = cielo(h);
      const t = ts / 1000;
      const g = ctx.createLinearGradient(0, 0, 0, H * 0.85);
      g.addColorStop(0, rgb(k.top));
      g.addColorStop(1, rgb(k.hor));
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, W, H);

      if (k.estrellas > 0) {
        for (const s of estrellas) {
          ctx.fillStyle = `rgba(255,244,230,${k.estrellas * (0.5 + 0.5 * Math.sin(t * 1.3 + s.p))})`;
          ctx.fillRect(s.x * W, s.y * H, s.s * dpr, s.s * dpr);
        }
      }
      const hh = ((h % 24) + 24) % 24;
      if (hh > 6 && hh < 19) {
        const p = (hh - 6) / 13;
        const sx = W * (0.08 + 0.84 * p);
        const sy = H * 0.78 - Math.sin(Math.PI * p) * H * 0.62;
        const bajo = 1 - Math.sin(Math.PI * p);
        const c = LC(esc.halo[0], esc.halo[1], bajo);
        const halo = ctx.createRadialGradient(sx, sy, 0, sx, sy, H * (0.25 + 0.35 * bajo));
        halo.addColorStop(0, rgb(c, 0.55 + 0.25 * bajo));
        halo.addColorStop(1, rgb(c, 0));
        ctx.fillStyle = halo;
        ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = 'rgba(255,250,238,.95)';
        ctx.beginPath();
        ctx.arc(sx, sy, 4.2 * dpr, 0, 7);
        ctx.fill();
      }
      if (k.estrellas > 0.3) {
        ctx.fillStyle = `rgba(214,200,180,${k.estrellas})`;
        if (esc.lunas === 2) {
          const fo = (t * 0.018) % 1, de = (t * 0.004 + 0.3) % 1;
          ctx.beginPath();
          ctx.ellipse(W * fo, H * (0.32 - Math.sin(Math.PI * fo) * 0.18), 3.2 * dpr, 2.4 * dpr, 0.4, 0, 7);
          ctx.fill();
          ctx.beginPath();
          ctx.arc(W * de, H * (0.18 - Math.sin(Math.PI * de) * 0.08), 1.6 * dpr, 0, 7);
          ctx.fill();
        } else {
          ctx.beginPath();
          ctx.arc(W * 0.22, H * 0.2, 7 * dpr, 0, 7);
          ctx.fill();
        }
      }
      crestas.forEach((f, i) => {
        const c = esc.tierra[i].map((v, j) => v * k.luz + (j === 2 ? 14 : 4) * (1 - k.luz));
        ctx.fillStyle = rgb(c);
        ctx.beginPath();
        ctx.moveTo(0, H);
        for (let x = 0; x <= W; x += 4 * dpr) ctx.lineTo(x, f(x / W) * H);
        ctx.lineTo(W, H);
        ctx.fill();
        if (i === 1) (esc.base === 'cupula' ? cupula : casas)(f, k, t);
      });
      for (const d of polvo) {
        if (!reducido) d.x = (d.x + d.v) % 1;
        ctx.fillStyle = rgb(esc.polvo, d.a * (0.4 + 0.6 * k.luz));
        ctx.fillRect(d.x * W, d.y * H, d.s * dpr, d.s * dpr);
      }
    }

    function cupula(f, k, t) {
      const cx = W * 0.66, gy = f(0.66) * H + 2 * dpr, r = Math.min(W * 0.1, H * 0.26);
      const noche = 1 - k.luz;
      ctx.fillStyle = rgb([60, 44, 48].map((v) => v * (0.5 + 0.5 * k.luz)));
      ctx.fillRect(cx + r * 0.85, gy - r * 0.42, r * 1.1, r * 0.42);
      ctx.fillRect(cx - r * 1.9, gy - r * 0.3, r * 1.0, r * 0.3);
      ctx.fillStyle = `rgba(255,196,120,${0.25 + 0.75 * noche})`;
      for (let i = 0; i < 3; i++) ctx.fillRect(cx + r * (0.98 + i * 0.3), gy - r * 0.3, r * 0.12, r * 0.1);
      ctx.fillRect(cx - r * 1.75, gy - r * 0.2, r * 0.12, r * 0.08);
      const brillo = ctx.createRadialGradient(cx, gy, 0, cx, gy, r);
      brillo.addColorStop(0, `rgba(255,200,140,${0.15 + 0.55 * noche})`);
      brillo.addColorStop(1, `rgba(170,215,230,${0.12 + 0.1 * k.luz})`);
      ctx.fillStyle = brillo;
      ctx.beginPath();
      ctx.arc(cx, gy, r, Math.PI, 0);
      ctx.fill();
      ctx.strokeStyle = `rgba(225,240,245,${0.5 + 0.3 * k.luz})`;
      ctx.lineWidth = 1.2 * dpr;
      ctx.beginPath();
      ctx.arc(cx, gy, r, Math.PI, 0);
      ctx.stroke();
      ctx.lineWidth = 0.7 * dpr;
      ctx.strokeStyle = 'rgba(225,240,245,.35)';
      for (const o of [-0.5, 0, 0.5]) {
        ctx.beginPath();
        ctx.ellipse(cx, gy, Math.abs(o) * r || 0.01, r, 0, Math.PI, 0);
        ctx.stroke();
      }
      ctx.beginPath();
      ctx.ellipse(cx, gy - r * 0.5, r * 0.87, r * 0.12, 0, Math.PI, 0);
      ctx.stroke();
      ctx.strokeStyle = rgb([70, 52, 54]);
      ctx.lineWidth = 1.2 * dpr;
      ctx.beginPath();
      ctx.moveTo(cx + r * 1.6, gy - r * 0.42);
      ctx.lineTo(cx + r * 1.6, gy - r * 1.3);
      ctx.stroke();
      ctx.fillStyle = `rgba(255,90,70,${Math.sin(t * 3) > 0 ? 1 : 0.15})`;
      ctx.beginPath();
      ctx.arc(cx + r * 1.6, gy - r * 1.32, 1.8 * dpr, 0, 7);
      ctx.fill();
    }

    function casas(f, k) {
      const noche = 1 - k.luz;
      const r = Math.min(W * 0.05, H * 0.12);
      [0.55, 0.63, 0.7, 0.79].forEach((px, i) => {
        const cx = W * px, gy = f(px) * H + 3 * dpr, w = r * (i % 2 ? 1.2 : 1.5), h = r * (i % 2 ? 0.9 : 1.1);
        ctx.fillStyle = rgb([196, 170, 140].map((v) => v * (0.35 + 0.65 * k.luz)));
        ctx.fillRect(cx - w / 2, gy - h, w, h);
        ctx.fillStyle = rgb([150, 70, 52].map((v) => v * (0.35 + 0.65 * k.luz)));
        ctx.beginPath();
        ctx.moveTo(cx - w * 0.62, gy - h);
        ctx.lineTo(cx, gy - h - r * 0.75);
        ctx.lineTo(cx + w * 0.62, gy - h);
        ctx.fill();
        ctx.fillStyle = `rgba(255,200,120,${0.15 + 0.85 * noche})`;
        ctx.fillRect(cx - w * 0.25, gy - h * 0.6, w * 0.18, h * 0.25);
      });
    }

    let vivo = false;
    function bucle(ts) {
      pintar(ts);
      if (!reducido || forzada != null) requestAnimationFrame(bucle);
      else vivo = false;
    }
    function arrancar() {
      if (vivo) return;
      vivo = true;
      requestAnimationFrame(bucle);
    }
    if (reducido) setInterval(() => pintar(0), 60000);
    arrancar();

    return {
      escena(nombre) {
        esc = ESCENAS[nombre] || ESCENAS.marte;
        pintar(0);
      },
      pintar: () => pintar(performance.now()),
      // Lleva el cielo de una hora a otra (por ejemplo, de las 14:32 a las 09:00 del día siguiente).
      animar(desde, hasta, ms) {
        if (reducido) return Promise.resolve();
        return new Promise((fin) => {
          const t0 = performance.now();
          const paso = (now) => {
            const p = Math.min(1, (now - t0) / ms);
            const e = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
            forzada = desde + (hasta - desde) * e;
            if (p < 1) requestAnimationFrame(paso);
            else { forzada = null; fin(); }
          };
          requestAnimationFrame(paso);
          arrancar();
        });
      },
      horaForzada: () => forzada,
    };
  }

  root.AppSky = { crear };
})(window);
