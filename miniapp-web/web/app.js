/* Mini App: pinta lo que devuelve GET /api/estado (contrato v2.0) y llama a las rutas de escritura.
   No contiene reglas de juego: toda validación la hace el bot y aquí solo se muestra su `mensaje`. */
(function () {
  'use strict';

  const tg = window.Telegram && window.Telegram.WebApp;
  const initData = (tg && tg.initData) || '';
  const EN_TELEGRAM = !!initData;
  // <meta name="app-modo">: "demo" usa datos de ejemplo en todas partes; "api" habla con el API y,
  // fuera de Telegram, solo muestra una pantalla que pide abrirla desde Telegram.
  const metaModo = document.querySelector('meta[name="app-modo"]');
  const MODO = metaModo ? metaModo.content : 'demo';
  const DEMO = MODO === 'demo' || (MODO !== 'api' && !EN_TELEGRAM);
  const SOLO_TELEGRAM = !DEMO && !EN_TELEGRAM;
  const metaApi = document.querySelector('meta[name="app-api"]');
  const VERSION = 2; // contrato del API que entiende este front
  // El mock no va en el paquete de producción: vive en demo/ y solo se carga en modo demo.
  let mock = null;
  let api = null;
  const accion = AppApi.accion;
  function cargarScript(src) {
    return new Promise((ok, mal) => {
      const s = document.createElement('script');
      s.src = src;
      s.onload = ok;
      s.onerror = () => mal(new Error('No se ha podido cargar ' + src));
      document.head.appendChild(s);
    });
  }

  const $ = (sel, el) => (el || document).querySelector(sel);
  const $$ = (sel, el) => Array.from((el || document).querySelectorAll(sel));
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const arroba = (u) => '@' + esc(u);
  // Todo número del API que va a innerHTML pasa por aquí (un valor que no sea número sale como «NaN»).
  const num = (x) => esc(Number(x));
  const miles = (x) => String(Math.trunc(Number(x))).replace(/\B(?=(\d{3})+(?!\d))/g, '.');

  /* ---------- escenario y bienes ---------- */
  const ESCENARIOS = {
    marte: { marca: 'Colonia', dia: 'Sol' },
    aldea: { marca: 'Aldea', dia: 'Día' },
  };
  // La marca es neutra y va por escenario.
  // Antes de tener datos, <meta name="app-escenario"> (o, si falta, un subdominio aldea.… o colonia.…)
  // da una pista para la marca y el paisaje. Cuando llega `partida.escenario`, manda ese.
  const metaEsc = document.querySelector('meta[name="app-escenario"]');
  const PISTA = (metaEsc && ESCENARIOS[metaEsc.content] ? metaEsc.content : null)
    || { aldea: 'aldea', colonia: 'marte' }[location.hostname.split('.')[0]] || null;
  const escenario = () => ESCENARIOS[(st.E && st.E.partida.escenario) || PISTA] || { marca: 'Partida', dia: 'Día' };

  // Forma y color por nombre del bien; si el escenario es otro, por posición.
  const VISUAL = {
    hielo: ['cristal', '#9fd8e8'], musgo: ['mata', '#94b86c'], fibra: ['hebras', '#dbb97b'],
    regolito: ['rocas', '#c8653d'], esporas: ['puntos', '#c99dd8'], poliuretano: ['bloque', '#e9e3d5'],
    leche: ['gota', '#f1ece0'], cuerda: ['hebras', '#cfa96a'], barro: ['rocas', '#9a6a48'],
    semillas: ['puntos', '#d9c27a'], tinte: ['gota', '#6f8fe0'], resina: ['bloque', '#d99a3c'],
  };
  const FORMAS = ['cristal', 'mata', 'hebras', 'rocas', 'puntos', 'bloque'];
  const COLORES = ['#9fd8e8', '#94b86c', '#dbb97b', '#c8653d', '#c99dd8', '#e9e3d5'];
  let B = {};
  function cargarBienes(bienes) {
    B = {};
    bienes.forEach((b, i) => {
      const v = VISUAL[b.nombre.toLowerCase()] || [FORMAS[i % FORMAS.length], COLORES[i % COLORES.length]];
      B[b.inicial] = { ...b, forma: v[0], color: v[1] };
    });
  }
  const nombre = (i) => (B[i] ? B[i].nombre : i);

  function icono(i, s) {
    s = s || 28;
    const b = B[i] || { forma: 'bloque', color: '#888' };
    const c = b.color;
    const p = {
      cristal: `<path d="M16 3l11 6.5v13L16 29 5 22.5v-13z" fill="${c}"/><path d="M16 3v26M5 9.5l22 13M27 9.5l-22 13" stroke="#fff" stroke-opacity=".55" stroke-width="1.2"/>`,
      mata: `<circle cx="11" cy="19" r="7" fill="${c}"/><circle cx="20" cy="14" r="8" fill="${c}" fill-opacity=".85"/><circle cx="22" cy="22" r="5" fill="${c}" fill-opacity=".7"/>`,
      hebras: `<path d="M6 26C10 16 14 10 26 6M8 27c5-9 9-14 19-17M5 22c4-8 9-13 17-17" stroke="${c}" stroke-width="2.4" fill="none" stroke-linecap="round"/>`,
      rocas: `<path d="M4 25l5-9 7 2 4-7 8 14z" fill="${c}"/><path d="M14 25l3-5 5 5z" fill="#000" fill-opacity=".25"/>`,
      puntos: `<g fill="${c}"><circle cx="9" cy="10" r="3"/><circle cx="20" cy="8" r="2.2"/><circle cx="16" cy="17" r="3.6"/><circle cx="25" cy="19" r="2.6"/><circle cx="9" cy="23" r="2.4"/><circle cx="19" cy="26" r="1.8"/></g>`,
      bloque: `<path d="M6 11l10-5 10 5v11l-10 5-10-5z" fill="${c}"/><path d="M6 11l10 5 10-5M16 16v11" stroke="#000" stroke-opacity=".25" stroke-width="1.2" fill="none"/>`,
      gota: `<path d="M16 4C11 12 8 16 8 20a8 8 0 0016 0c0-4-3-8-8-16z" fill="${c}"/><path d="M12 20a4 4 0 004 4" stroke="#fff" stroke-opacity=".5" stroke-width="1.4" fill="none"/>`,
    }[b.forma];
    return `<svg class="ic" viewBox="0 0 32 32" width="${s}" height="${s}" aria-hidden="true">${p}</svg>`;
  }

  /* ---------- cantidades (centésimas) y horas (Madrid) ---------- */
  function fmtC(i, c) {
    const n = c / 100;
    return B[i] && B[i].perecedero
      ? n.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
      : n.toLocaleString('es-ES', { maximumFractionDigits: 2 });
  }
  const cant = (x) => `${fmtC(x.bien, x.cantidad_c)} ${esc(nombre(x.bien))}`;
  function aCentesimas(txt) {
    const n = Number(String(txt).trim().replace(',', '.'));
    return Number.isFinite(n) ? Math.round(n * 100) : NaN;
  }

  const partes = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Europe/Madrid', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  });
  function madrid(ms) {
    const o = {};
    for (const p of partes.formatToParts(new Date(ms))) o[p.type] = p.value;
    return { fecha: `${o.year}-${o.month}-${o.day}`, h: +o.hour, m: +o.minute, s: +o.second };
  }
  const hm = (ms) => { const x = madrid(ms); return `${String(x.h).padStart(2, '0')}:${String(x.m).padStart(2, '0')}`; };
  const horaDec = (ms) => { const x = madrid(ms); return x.h + x.m / 60 + x.s / 3600; };
  const DIA_MS = 864e5;
  const fechaMs = (f) => Date.UTC(+f.slice(0, 4), +f.slice(5, 7) - 1, +f.slice(8, 10));
  const fechaDia1 = (p) => fechaMs(madrid(Date.parse(p.arranque)).fecha);
  const diaDe = (ts, p) => Math.round((fechaMs(madrid(Date.parse(ts)).fecha) - fechaDia1(p)) / DIA_MS) + 1;
  const SEMANA = ['dom', 'lun', 'mar', 'mié', 'jue', 'vie', 'sáb'];
  const diaSemana = (p, n) => SEMANA[new Date(fechaDia1(p) + (n - 1) * DIA_MS).getUTCDay()];
  const semanaDe = (ms) => SEMANA[new Date(fechaMs(madrid(ms).fecha)).getUTCDay()];
  const textos = () => (st.E && st.E.escenario_textos) || {};
  function duracion(ms) {
    const min = Math.max(0, Math.floor(ms / 60000));
    const h = Math.floor(min / 60);
    return h ? `${h} h ${min % 60} min` : `${min} min`;
  }

  /* ---------- estado local ---------- */
  const st = {
    E: null,
    reg: [],
    desfase: 0,
    tab: 'almacen',
    mios: new Set(), // números de operaciones hechas desde esta app (no se avisan)
    retiradas: new Set(),
    vistas: new Set(), // ofertas ya pintadas (para animar solo las nuevas)
    bloqueado: false,
    pausaHasta: 0,
  };
  const ahora = () => Date.now() + st.desfase;
  const inv = () => Object.fromEntries((st.E ? st.E.inventario : []).map((x) => [x.bien, x]));
  const tengo = (i) => { const x = inv()[i]; return x ? x.cantidad_c : 0; };
  const enJuego = () => st.E && st.E.partida.estado === 'en_juego';
  // v2: el encargo de hoy es un objeto {dia, entrega, bienes} o null.
  const encargoBienes = (E) => ((E || st.E).encargo ? (E || st.E).encargo.bienes : []);
  const misDias = (E) => (E || st.E).mis_dias || { dias: [], cumplidos: 0, racha: 0 };

  /* ---------- Telegram ---------- */
  if (EN_TELEGRAM) {
    try { tg.ready(); tg.expand(); } catch (e) { /* versión antigua */ }
    try { tg.setHeaderColor('#150f13'); tg.setBackgroundColor('#150f13'); } catch (e) { /* idem */ }
    try { if (tg.disableVerticalSwipes) tg.disableVerticalSwipes(); } catch (e) { /* idem */ }
  }
  function vibrar(tipo) {
    if (!EN_TELEGRAM) return;
    try { tg.HapticFeedback.notificationOccurred(tipo); } catch (e) { /* sin háptica */ }
  }

  /* ---------- cielo ---------- */
  const cielo = AppSky.crear($('#cielo'), () => horaDec(ahora()));

  /* ---------- carga y sondeo ---------- */
  let enCurso = null;
  function refrescar() {
    if (!api) return Promise.resolve();
    if (enCurso) return enCurso;
    enCurso = (async () => {
      try {
        const desde = st.reg.length ? st.reg[st.reg.length - 1].numero : null;
        const t0 = Date.now();
        const E = await api.estado(desde);
        if (E.version !== VERSION) {
          bloquear('Hay que actualizar la app', `Esta app entiende la versión ${VERSION} del servidor y el servidor responde con la ${esc(E.version)}. Cierra la app y vuelve a abrirla; si sigue igual, avisa al organizador.`);
          return;
        }
        st.desfase = Date.parse(E.ahora) - Math.round((t0 + Date.now()) / 2);
        const previo = st.E;
        if (!previo || previo.partida.escenario !== E.partida.escenario) cielo.escena(E.partida.escenario);
        cargarBienes(E.bienes);
        let nuevos = [];
        if (desde == null) st.reg = E.registro.slice();
        else {
          nuevos = E.registro.filter((r) => r.numero > desde);
          st.reg.push(...nuevos);
        }
        st.reg.sort((a, b) => a.numero - b.numero);
        st.E = E;
        $('#red').hidden = true;
        pintar();
        avisar(previo, E, nuevos);
      } catch (e) {
        tratarError(e, true);
      } finally {
        enCurso = null;
      }
    })();
    return enCurso;
  }

  function tratarError(e, sondeo) {
    if (!(e instanceof AppApi.ApiError)) throw e;
    if (e.status === 0) {
      $('#red').hidden = false;
      if (!sondeo) aviso(e.mensaje, 'error');
      return true;
    }
    if (e.code === 'init_data_caducado') return bloquear('Hay que volver a abrir la app', 'Telegram ha caducado tu sesión. Cierra la app y vuelve a abrirla desde el bot o desde el enlace fijado en el grupo.');
    if (e.code === 'init_data_invalido') return bloquear('Abre la app desde Telegram', 'No se ha podido comprobar quién eres. Ábrela con el botón del bot o con el enlace fijado en el grupo.');
    if (e.code === 'no_inscrito') return bloquear('No estás inscrito en la partida', 'Para jugar, abre el bot y pulsa Iniciar: el organizador aprobará tu solicitud. Si te dieron un código, escribe <code>/start</code> y el código. Cuando estés dentro, vuelve a abrir la app.');
    if (e.code === 'demasiadas_peticiones') st.pausaHasta = Date.now() + 60000;
    if (!sondeo || e.code === 'demasiadas_peticiones') aviso(e.mensaje, 'error');
    return false;
  }
  function bloquear(titulo, html) {
    st.bloqueado = true;
    const el = $('#bloqueo');
    el.innerHTML = `<div class="eyebrow">${esc(escenario().marca)}</div><h2>${esc(titulo)}</h2><p>${html}</p>`;
    el.hidden = false;
    return true;
  }

  setInterval(() => {
    if (document.visibilityState === 'visible' && !st.bloqueado && Date.now() > st.pausaHasta) refrescar();
  }, 15000);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && !st.bloqueado && Date.now() > st.pausaHasta) refrescar();
  });
  setInterval(() => { if (st.E) pintarReloj(); }, 20000);

  /* ---------- eventos de la noche (v1.3) ---------- */
  const claveEvento = (e) => `${Number(e.noche)}|${e.tipo}|${e.bien}`;
  // Devuelve HTML ya escapado. Sin artículos delante del bien (cada escenario tiene géneros distintos).
  function textoEvento(e) {
    const n = esc(nombre(e.bien));
    if (e.tipo === 'plaga') return `Noche ${num(e.noche)}: plaga en ${n}. Cada uno pierde un tercio de su ${n}.`;
    if (e.tipo === 'cosecha' || e.tipo === 'buena_cosecha') return `Noche ${num(e.noche)}: buena cosecha de ${n}. Cada uno recibe 1 ${n}.`;
    return `Noche ${num(e.noche)}: ${esc(e.tipo)} (${n}).`;
  }
  const eventos = (E) => (Array.isArray(E.eventos) ? E.eventos : []);

  /* ---------- avisos entre sondeos ---------- */
  const CLAVE_VISTO = () => `app.visto.${st.E.yo.usuario}`;
  function avisar(previo, E, nuevos) {
    const yo = E.yo.usuario;
    if (!previo) {
      if (DEMO) return;
      try {
        const v = JSON.parse(localStorage.getItem(CLAVE_VISTO()) || 'null');
        const n = v ? E.partida.medianoches_pasadas - v.medianoches : 0;
        if (n > 0) {
          const per = E.bienes.find((b) => b.perecedero);
          // Sin artículo delante del bien: cada escenario tiene nombres de género distinto.
          aviso(`${n === 1 ? 'Ha pasado 1 medianoche' : `Han pasado ${n} medianoches`} desde tu última visita. ${per ? `${per.nombre}: −${Number(E.partida.tasa_perecedero_pct)} % cada noche. ` : ''}Las ofertas abiertas caducaron.`);
        }
        if (v && Array.isArray(v.eventos)) {
          const vistos = new Set(v.eventos);
          eventos(E).filter((e) => !vistos.has(claveEvento(e))).forEach((e) => aviso(textoEvento(e), null, true));
        }
      } catch (e) { /* sin almacenamiento */ }
      guardarVisto(E);
      return;
    }
    // Al cerrarse la partida solo sale la hoja de cierre: lo del día 5 y lo pendiente de la cola
    // ya está en ella o en el Registro, y un aviso encima la taparía.
    if (E.partida.estado === 'cerrada' && previo.partida.estado !== 'cerrada') {
      colaAvisos.length = 0;
      document.querySelectorAll('#app .toast').forEach((t) => t.remove());
      mostrarCierre();
      guardarVisto(E);
      return;
    }
    for (const r of nuevos) {
      if (st.mios.has(r.numero)) continue;
      if (r.tipo === 'INTERCAMBIO' && r.de === yo) aviso(`${arroba(r.a)} aceptó tu oferta #${num(r.oferta_id)}: recibes ${cant(r.recibe)}`, 'ok', true);
      else if (r.tipo === 'TRANSFERENCIA' && r.a === yo) aviso(`${arroba(r.de)} te ha dado ${cant(r.da)}`, 'ok', true);
      else if (r.tipo === 'AJUSTE' && r.a === yo) aviso(`Ajuste del organizador: ${cant(r.da)}${r.motivo ? ' · ' + esc(r.motivo) : ''}`, null, true);
    }
    const p0 = previo.partida, p1 = E.partida;
    // v2: el día que acaba de cerrarse (entrega a medianoche o al cierre), todo o nada.
    const d0 = misDias(previo).dias.length, d1 = misDias(E).dias;
    for (const x of d1.slice(d0)) {
      aviso(x.cumplido
        ? `${esc(escenario().dia)} ${num(x.dia)} cumplido: encargo entregado.`
        : `${esc(escenario().dia)} ${num(x.dia)} sin cumplir: no se ha entregado nada.`, x.cumplido ? 'ok' : null, true);
    }
    if (p1.medianoches_pasadas > p0.medianoches_pasadas) {
      const per = E.bienes.find((b) => b.perecedero);
      aviso(`Medianoche. ${per ? `${esc(per.nombre)}: −${num(p1.tasa_perecedero_pct)} %. ` : ''}Las ofertas abiertas han caducado.`, null, true);
      if (per) resaltar([per.inicial]);
    }
    if (E.encargo && (!previo.encargo || previo.encargo.dia !== E.encargo.dia)) {
      aviso(`Nuevo encargo para hoy (${esc(escenario().dia.toLowerCase())} ${num(E.encargo.dia)}).`, null, true);
    }
    const yaVistos = new Set(eventos(previo).map(claveEvento));
    eventos(E).filter((e) => !yaVistos.has(claveEvento(e))).forEach((e) => aviso(textoEvento(e), null, true));
    // «Esta noche: −4 Fibra, +2 Cuerda»: la diferencia del almacén sin el perecedero (ya avisado arriba):
    // la entrega, si la hubo, la reposición y el suceso de la noche.
    // Solo si en este sondeo no hay operaciones tuyas, para no mezclarlas con lo de la noche.
    if (p1.medianoches_pasadas > p0.medianoches_pasadas && !nuevos.some((r) => r.de === yo || r.a === yo)) {
      const antes = Object.fromEntries(previo.inventario.map((x) => [x.bien, x.cantidad_c]));
      const ahora_ = Object.fromEntries(E.inventario.map((x) => [x.bien, x.cantidad_c]));
      const cambios = E.bienes.filter((b) => !b.perecedero).map((b) => [b.inicial, (ahora_[b.inicial] || 0) - (antes[b.inicial] || 0)]).filter(([, d]) => d);
      if (cambios.length) {
        aviso(`Esta noche: ${cambios.map(([i, d]) => `${d > 0 ? '+' : '−'}${fmtC(i, Math.abs(d))} ${esc(nombre(i))}`).join(', ')}.`, null, true);
        resaltar(cambios.map(([i]) => i));
      }
    }
    // Tus ofertas cerradas: las aceptadas ya se avisan por el registro y las caducadas con la medianoche.
    const yaCerradas = new Set((previo.mis_ofertas_cerradas || []).map((c) => c.id));
    for (const c of E.mis_ofertas_cerradas || []) {
      if (yaCerradas.has(c.id)) continue;
      if (c.estado === 'fallida') aviso(`Tu oferta #${num(c.id)} se ha cerrado sin intercambio: no tenías saldo suficiente cuando la aceptaron.`, 'error', true);
      else if (c.estado === 'cancelada' && !st.retiradas.has(c.id)) aviso(`Tu oferta #${num(c.id)} se ha retirado.`, null, true);
    }
    guardarVisto(E);
  }
  function guardarVisto(E) {
    if (DEMO) return;
    try {
      localStorage.setItem(CLAVE_VISTO(), JSON.stringify({ medianoches: E.partida.medianoches_pasadas, eventos: eventos(E).map(claveEvento) }));
    } catch (e) { /* idem */ }
  }

  const colaAvisos = [];
  let avisoActivo = false;
  // `html` = el texto ya viene escapado (lleva @usuarios o cantidades formateadas).
  function aviso(texto, tipo, html) {
    colaAvisos.push({ texto: html ? texto : esc(texto), tipo });
    if (!avisoActivo) siguienteAviso();
  }
  function siguienteAviso() {
    const a = colaAvisos.shift();
    if (!a) { avisoActivo = false; return; }
    avisoActivo = true;
    const t = document.createElement('div');
    t.className = 'toast' + (a.tipo ? ' ' + a.tipo : '');
    t.setAttribute('role', 'status');
    t.innerHTML = a.texto;
    $('#app').appendChild(t);
    setTimeout(() => { t.remove(); siguienteAviso(); }, 2800);
  }
  function resaltar(inis) {
    requestAnimationFrame(() => inis.forEach((i) => {
      const q = document.getElementById('q-' + i);
      if (q) { q.classList.remove('bump'); void q.offsetWidth; q.classList.add('bump'); }
    }));
  }

  /* ---------- pintado ---------- */
  function pintar() {
    pintarReloj();
    pintarAlmacen();
    pintarMercado();
    pintarRegistro();
    pintarFab();
    if (DEMO) {
      const b = $('#demoNoche');
      const p = st.E.partida;
      b.textContent = p.estado === 'cerrada' ? 'Partida cerrada' : p.proxima_medianoche ? 'Simular medianoche' : 'Simular cierre';
      b.disabled = p.estado !== 'en_juego';
    }
  }

  function pintarReloj() {
    const p = st.E.partida;
    const e = escenario();
    $('#marca').textContent = e.marca;
    document.title = e.marca;
    $('#subMarca').textContent = p.estado === 'en_juego' || p.estado === 'pausada'
      ? `${e.dia} ${p.dia} de ${p.dias_totales}` + (p.estado === 'pausada' ? ' · en pausa' : '')
      : { inscripcion: 'Inscripción abierta', generada: 'A punto de empezar', cerrada: 'Partida cerrada' }[p.estado] || p.estado;
    $('#reloj').textContent = hm(ahora());
    let cuenta = '';
    if (p.estado === 'en_juego') {
      if (p.proxima_medianoche) cuenta = 'medianoche en ' + duracion(Date.parse(p.proxima_medianoche) - ahora());
      else cuenta = 'cierre en ' + duracion(Date.parse(p.cierre) - ahora());
    }
    $('#cuenta').textContent = cuenta;
    const dias = [];
    for (let n = 1; n <= p.dias_totales; n++) {
      const cls = p.estado === 'cerrada' || n < p.dia ? 'past' : n === p.dia && p.estado !== 'inscripcion' && p.estado !== 'generada' ? 'now' : '';
      dias.push(`<span class="${cls}">${diaSemana(p, n)}</span>`);
    }
    $('#dias').innerHTML = dias.join('');
  }

  function avisoEstado() {
    const p = st.E.partida;
    const empieza = p.arranque ? ` Empieza el ${semanaDe(Date.parse(p.arranque))} ${madrid(Date.parse(p.arranque)).fecha.slice(8)}/${madrid(Date.parse(p.arranque)).fecha.slice(5, 7)} a las ${hm(Date.parse(p.arranque))}.` : '';
    if (p.estado === 'inscripcion') return `<div class="aviso"><b>La partida aún no ha empezado</b>La inscripción está abierta.${empieza} Entonces verás aquí tu inventario y tu encargo.</div>`;
    if (p.estado === 'generada') return `<div class="aviso"><b>La partida empieza pronto</b>El reparto ya está hecho.${empieza} Entonces verás aquí tu inventario y tu encargo.</div>`;
    if (p.estado === 'pausada') return `<div class="aviso"><b>Partida en pausa</b>No se puede comerciar hasta que el organizador la reanude.</div>`;
    if (p.estado === 'cerrada') {
      const c = st.E.cierre || { dias_cumplidos: 0, papeletas: 0 };
      const n = Number(c.dias_cumplidos);
      return n > 0
        ? `<div class="aviso ok"><b>Partida cerrada</b>Has cumplido ${num(n)} de ${num(p.dias_totales)} días: ${textoPapeletas(c.papeletas)}.</div>`
        : `<div class="aviso"><b>Partida cerrada</b>No has cumplido ningún día: no tienes papeletas para el sorteo.</div>`;
    }
    return '';
  }

  const textoPapeletas = (n) => (Number(n) === 1 ? 'tienes 1 papeleta para el sorteo' : `tienes ${num(n)} papeletas para el sorteo`);
  // v2: premio por sorteo (una papeleta por día cumplido) y el bloque que lo decide.
  function textoPremio() {
    const p = st.E.partida, s = st.E.sorteo;
    if (!(Number(p.premio_sats) > 0)) return 'Esta partida no tiene premio: se juega por la clasificación.';
    return `Premio: ${miles(p.premio_sats)} sats para una persona, por sorteo. Una papeleta por cada día cumplido.`
      + (s && s.bloque != null ? ` Lo decide el bloque de Bitcoin de altura ${miles(s.bloque)}, fijado al arrancar.` : '');
  }
  // v2: tus días (cumplido, sin cumplir o por jugar), el total y la racha desde 2.
  function pintarDias() {
    const E = st.E, p = E.partida;
    if (['inscripcion', 'generada'].includes(p.estado)) return '';
    const md = misDias(E);
    const hecho = new Map(md.dias.map((x) => [Number(x.dia), x.cumplido]));
    const casillas = [];
    for (let n = 1; n <= p.dias_totales; n++) {
      const c = hecho.has(n) ? (hecho.get(n) ? 'ok' : 'no') : 'pend';
      const t = c === 'ok' ? 'cumplido' : c === 'no' ? 'sin cumplir' : 'por jugar';
      casillas.push(`<span class="dia-c ${c}" title="${esc(escenario().dia)} ${n}: ${t}"><b>${n}</b><i>${c === 'ok' ? '✓' : c === 'no' ? '·' : ''}</i></span>`);
    }
    const racha = Number(md.racha) >= 2 ? ` · racha de ${num(md.racha)} días` : '';
    return `<div class="mis-dias">
        <div class="grupo-head"><span class="eyebrow">Tus días</span><span class="cupo">${num(md.cumplidos)} de ${num(p.dias_totales)} cumplidos${racha}</span></div>
        <div class="dias-c">${casillas.join('')}</div>
        <p class="nota">${textoPremio()}</p></div>`;
  }

  function pintarAlmacen() {
    const E = st.E, p = E.partida, I = inv();
    const cierre = Date.parse(p.cierre);
    const filas = E.bienes.map((b) => {
      const x = I[b.inicial], q = x ? x.cantidad_c : 0;
      const enc = encargoBienes(E).find((r) => r.bien === b.inicial);
      const sub = b.perecedero
        ? `<span class="melt">Perecedero · ${esc(textos().deterioro || 'pierde')} un ${num(p.tasa_perecedero_pct)} % cada medianoche${x && x.tras_medianoche_c != null ? ` · tras la próxima: ${fmtC(b.inicial, x.tras_medianoche_c)}` : ''}</span>`
        : enc ? 'En tu encargo de hoy' : 'No se estropea';
      return `<div class="inv-row ${q ? '' : 'zero'}">${icono(b.inicial, 32)}<div><div class="name">${esc(b.nombre)}</div><div class="sub">${sub}</div></div><div class="qty" id="q-${esc(b.inicial)}">${fmtC(b.inicial, q)}</div></div>`;
    }).join('');
    let encargo = '';
    const enc = encargoBienes(E);
    if (enc.length) {
      const hechos = enc.filter((r) => tengo(r.bien) >= r.cantidad_c).length;
      const reqs = enc.map((r) => {
        const h = tengo(r.bien), ok = h >= r.cantidad_c;
        return `<div class="req ${ok ? 'done' : ''}">${icono(r.bien, 24)}<div><div>${esc(nombre(r.bien))}</div><div class="bar"><i style="width:${Math.min(100, (h / r.cantidad_c) * 100)}%"></i></div></div><div class="num">${fmtC(r.bien, Math.min(h, r.cantidad_c))} / ${fmtC(r.bien, r.cantidad_c)}${ok ? ' ✓' : ''}</div></div>`;
      }).join('');
      const cuando = E.encargo.entrega === 'cierre'
        ? `al cierre, ${semanaDe(cierre)} a las ${hm(cierre)}`
        : 'a medianoche';
      encargo = `<div class="order">
        <div class="order-head"><div><div class="eyebrow">Tu encargo de hoy · ${esc(escenario().dia.toLowerCase())} ${num(E.encargo.dia)} de ${num(p.dias_totales)}</div><h2>${hechos} de ${enc.length} completos</h2></div><span class="stamp">Solo tú</span></div>
        ${reqs}
        <p class="nota">Si lo tienes completo ${cuando}, se entrega y cuenta como día cumplido. Todo o nada: si falta algo, no se entrega nada y tu almacén no cambia.</p></div>`;
    }
    const noches = `${num(p.medianoches_pasadas)} de ${num(p.medianoches_totales)} medianoches pasadas.`;
    $('#v-almacen').innerHTML = `${avisoEstado()}${encargo}${pintarDias()}
      <div class="sec-head"><div><div class="eyebrow">Tu almacén · ${arroba(E.yo.usuario)}</div><h2>Inventario</h2></div>
        <button class="btn ghost" id="btnDar" type="button" ${enJuego() ? '' : 'disabled'}>Dar…</button></div>
      <div class="inv">${filas}</div>
      <p class="nota">${noches} Lo que tienes no lo ve ${textos().jugador ? `ningún otro ${esc(textos().jugador)}` : 'nadie más'}. Cada noche ${esc(textos().lugar || 'la partida')} repone lo consumido y lo reparte.</p>`;
    $('#btnDar').onclick = () => abrirDar();
  }

  function tarjetaOferta(o) {
    const p = st.E.partida;
    let acciones;
    if (!enJuego()) acciones = '<button class="btn" type="button" disabled>Mercado cerrado</button>';
    else if (o.mia) acciones = `<button class="btn ghost" type="button" data-retirar="${num(o.id)}">Retirar</button>`;
    else acciones = `<button class="btn ghost" type="button" data-contra="${num(o.id)}" ${ofertasLlenas() ? 'disabled title="Retira alguna de tus ofertas para publicar otra"' : ''}>Contraofertar</button><button class="btn" type="button" data-aceptar="${num(o.id)}">Aceptar</button>`;
    const nueva = !st.vistas.has(o.id) && st.vistas.size > 0;
    const caduca = p.proxima_medianoche ? `caduca ${hm(Date.parse(p.proxima_medianoche))}` : 'caduca al cierre';
    const pill = o.mia ? '<span class="pill mine">tuya</span>' : o.para_mi ? '<span class="pill">para ti</span>' : '';
    return `<article class="offer ${o.mia ? 'mine' : ''} ${o.para_mi ? 'forme' : ''} ${nueva ? 'new' : ''}">
      <div class="offer-meta"><span><span class="id">#${num(o.id)}</span> · <b>${arroba(o.autor)}</b>${o.destinatario ? ' → ' + arroba(o.destinatario) : ' · abierta a todos'}${pill}</span><span>${hm(Date.parse(o.creada))} · ${caduca}</span></div>
      <div class="swap">
        <div class="side">${icono(o.da.bien, 30)}<div><div class="l">${o.mia ? 'Das' : 'Da'}</div><div><span class="q">${fmtC(o.da.bien, o.da.cantidad_c)}</span> <span class="g">${esc(nombre(o.da.bien))}</span></div></div></div>
        <div class="arrow" aria-hidden="true">⇄</div>
        <div class="side">${icono(o.pide.bien, 30)}<div><div class="l">${o.mia ? 'Pides' : 'Pide'}</div><div><span class="q">${fmtC(o.pide.bien, o.pide.cantidad_c)}</span> <span class="g">${esc(nombre(o.pide.bien))}</span></div></div></div>
      </div>
      <div class="offer-actions">${acciones}</div></article>`;
  }

  function pintarMercado() {
    const E = st.E;
    const el = $('#v-mercado');
    // Tus ofertas en una sección fija arriba (como mucho `ofertas_abiertas_max`), y debajo las de los
    // demás en el orden del API. No es un filtro por necesidad: solo separa lo que tú has publicado.
    const mias = E.ofertas.filter((o) => o.mia);
    const otras = E.ofertas.filter((o) => !o.mia);
    const cupo = maxOfertas() != null ? `<span class="cupo ${ofertasLlenas() ? 'lleno' : ''}">${num(mias.length)} de ${num(maxOfertas())}</span>` : '';
    const vacio = enJuego() ? 'No hay ofertas de los demás ahora mismo.' : 'No se puede comerciar ahora.';
    el.innerHTML = `${E.partida.estado === 'en_juego' ? '' : avisoEstado()}
      <div class="sec-head"><div><div class="eyebrow">${E.ofertas.length} ${E.ofertas.length === 1 ? 'oferta abierta' : 'ofertas abiertas'}</div><h2>Mercado</h2></div></div>
      <p class="nota">Una cosa por otra. Publicar no reserva nada: el saldo se comprueba al aceptar. Las ofertas caducan a medianoche.</p>
      ${enJuego() || mias.length ? `<section class="grupo" aria-label="Tus ofertas">
        <div class="grupo-head"><span class="eyebrow">Tus ofertas</span>${cupo}</div>
        ${mias.length ? `<div class="offers">${mias.map(tarjetaOferta).join('')}</div>` : '<p class="nota">No tienes ofertas abiertas.</p>'}
      </section>` : ''}
      <section class="grupo" aria-label="Ofertas de los demás">
        <div class="grupo-head"><span class="eyebrow">De los demás · ${num(otras.length)}</span></div>
        <div class="offers">${otras.length ? otras.map(tarjetaOferta).join('') : `<div class="empty">${vacio}</div>`}</div>
      </section>`;
    E.ofertas.forEach((o) => st.vistas.add(o.id));
    if (!E.ofertas.length) st.vistas.add(-1);
    $$('[data-aceptar]', el).forEach((b) => { b.onclick = () => abrirAceptar(+b.dataset.aceptar); });
    $$('[data-contra]', el).forEach((b) => { b.onclick = () => abrirContraoferta(+b.dataset.contra); });
    $$('[data-retirar]', el).forEach((b) => { b.onclick = () => retirar(+b.dataset.retirar, b); });
    const paraMi = E.ofertas.filter((o) => !o.mia).length;
    const ins = $('#insignia');
    ins.textContent = paraMi;
    ins.hidden = !paraMi;
  }

  function textoRegistro(r) {
    if (r.tipo === 'INTERCAMBIO') return `<b>${arroba(r.de)}</b> da ${cant(r.da)} a <b>${arroba(r.a)}</b> por ${cant(r.recibe)}`;
    if (r.tipo === 'TRANSFERENCIA') return `<b>${arroba(r.de)}</b> da ${cant(r.da)} a <b>${arroba(r.a)}</b><span class="tag">sin contrapartida</span>`;
    if (r.tipo === 'AJUSTE') {
      const signo = r.da.cantidad_c > 0 ? '+' : '';
      return `Ajuste a <b>${arroba(r.a)}</b>: ${signo}${cant(r.da)}${r.motivo ? ` <span class="tag">${esc(r.motivo)}</span>` : ''}`;
    }
    return esc(r.tipo);
  }
  // v2: la misma clasificación que publica el Registro del grupo, tal cual: por grupos de días, sin
  // puesto (los empates se comparten) y solo quien lleva algún día. No se reordena ni se completa.
  function pintarClasificacion() {
    const c = st.E.clasificacion;
    if (!c) return '';
    const e = escenario();
    let cuerpo;
    if (!Number(c.tras_dia)) cuerpo = '<p class="nota">Sale tras la primera medianoche.</p>';
    else if (!c.grupos.length) cuerpo = '<p class="nota">Nadie ha cumplido todavía ningún encargo.</p>';
    else {
      const yo = st.E.yo.usuario;
      cuerpo = c.grupos.map((g) => `<div class="clas-row"><span class="clas-n">${num(g.dias)} ${Number(g.dias) === 1 ? 'día' : 'días'}</span><span>${
        g.jugadores.map((j) => `<span class="${j.usuario === yo ? 'yo' : ''}">${arroba(j.usuario)}${j.racha != null ? ` <small>(racha de ${num(j.racha)})</small>` : ''}</span>`).join(', ')}</span></div>`).join('');
    }
    return `<section class="clas" aria-label="Clasificación">
      <div class="grupo-head"><span class="eyebrow">Clasificación${Number(c.tras_dia) ? ` tras el ${esc(e.dia.toLowerCase())} ${num(c.tras_dia)}` : ''} · días cumplidos</span></div>
      ${cuerpo}</section>`;
  }

  let hashesPintados = 0;
  function pintarRegistro() {
    const E = st.E, p = E.partida, e = escenario();
    const h = E.hashes || { genesis: '', dias: [] };
    const corta = (x) => { x = String(x || '—'); return esc(x.length > 14 ? `${x.slice(0, 8)}…${x.slice(-4)}` : x); };
    const eslabones = [{ etiqueta: 'Génesis', hash: h.genesis }].concat(h.dias.map((d) => ({ etiqueta: `${esc(e.dia)} ${num(d.dia)}`, hash: d.hash })));
    const cadena = eslabones.map((x, i) => `${i ? '<span class="chain-arrow" aria-hidden="true">→</span>' : ''}<div class="link ${hashesPintados && i >= hashesPintados ? 'fresh' : ''}" title="${esc(x.hash)}"><div class="d">${x.etiqueta}</div><code>${corta(x.hash)}</code></div>`).join('');
    hashesPintados = eslabones.length;
    const yo = E.yo.usuario;
    // Por días, del más reciente al más antiguo. El evento de la noche N va arriba del día N,
    // porque ocurre al final de ese día.
    const porDia = new Map();
    const dia = (d) => porDia.get(d) || porDia.set(d, { ops: [], noche: [] }).get(d);
    for (const r of st.reg) dia(diaDe(r.ts, p)).ops.push(r);
    for (const ev of eventos(E)) dia(Number(ev.noche)).noche.push(ev);
    let filas = '';
    for (const d of [...porDia.keys()].sort((a, b) => b - a)) {
      const g = porDia.get(d);
      filas += `<div class="log-day">${esc(e.dia)} ${num(d)} · ${diaSemana(p, d)}</div>`;
      for (const ev of g.noche) filas += `<div class="log-row night"><time>noche</time><div>${textoEvento(ev)}</div></div>`;
      for (const r of g.ops.slice().reverse()) {
        const mia = r.de === yo || r.a === yo;
        filas += `<div class="log-row ${mia ? 'me' : ''}"><time>${hm(Date.parse(r.ts))}</time><div><span class="n">#${num(r.numero)}</span>${textoRegistro(r)}</div></div>`;
      }
    }
    $('#v-registro').innerHTML = `
      <div><div class="eyebrow">Público · con nombres</div><h2>Registro</h2></div>
      ${pintarClasificacion()}
      <div><div class="eyebrow" style="margin-bottom:8px">Cadena de hashes</div><div class="chain">${cadena}</div>
        <p class="nota" style="margin-top:6px">Cada noche se publica el hash del día encadenado al anterior. Retocar un día rompe todos los siguientes.</p></div>
      <div class="log">${filas || '<div class="empty">Todavía no hay operaciones.</div>'}</div>`;
    const chain = $('#v-registro .chain');
    if (chain) chain.scrollLeft = chain.scrollWidth;
  }

  /* ---------- pestañas ---------- */
  $$('.nav button').forEach((b) => { b.onclick = () => irA(b.dataset.tab); });
  function irA(t) {
    st.tab = t;
    $$('.nav button').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.tab === t)));
    ['almacen', 'mercado', 'registro'].forEach((v) => { $('#v-' + v).hidden = v !== t; });
    $('#vistas').scrollTop = 0;
    pintarFab();
  }
  // v1.3: como mucho `ofertas_abiertas_max` ofertas abiertas tuyas (null = sin límite). El API lo
  // comprueba igualmente; esto solo evita el error.
  const misAbiertas = () => st.E.ofertas.filter((o) => o.mia).length;
  const maxOfertas = () => (st.E.partida.ofertas_abiertas_max == null ? null : Number(st.E.partida.ofertas_abiertas_max));
  const ofertasLlenas = () => maxOfertas() != null && misAbiertas() >= maxOfertas();
  function pintarFab() {
    const b = $('#fab');
    b.hidden = st.tab !== 'mercado' || !enJuego();
    if (!st.E) return;
    b.disabled = ofertasLlenas();
    b.textContent = b.disabled ? 'Retira alguna para publicar otra' : '+ Ofrecer';
  }

  /* ---------- hojas ---------- */
  const capa = $('#capa');
  let alCerrarHoja = null;
  function hoja(html, montar) {
    capa.innerHTML = `<div class="scrim" id="scrim"><div class="sheet" role="dialog" aria-modal="true">${html}</div></div>`;
    $('#scrim').onclick = (ev) => { if (ev.target.id === 'scrim') cerrarHoja(); };
    const s = $('.sheet', capa);
    if (montar) montar(s);
    const f = $('input, select, .btn', s);
    if (f) f.focus({ preventScroll: true });
    if (EN_TELEGRAM) {
      try { alCerrarHoja = () => cerrarHoja(); tg.BackButton.onClick(alCerrarHoja); tg.BackButton.show(); } catch (e) { /* idem */ }
    }
    return s;
  }
  function cerrarHoja() {
    capa.innerHTML = '';
    if (EN_TELEGRAM && alCerrarHoja) {
      try { tg.BackButton.offClick(alCerrarHoja); tg.BackButton.hide(); } catch (e) { /* idem */ }
      alCerrarHoja = null;
    }
  }
  document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape' && capa.innerHTML) cerrarHoja(); });

  function mostrarError(s, e) {
    if (tratarErrorBloqueante(e)) { cerrarHoja(); return; }
    const p = $('.err', s);
    p.textContent = e.mensaje;
    p.hidden = false;
    vibrar('error');
  }
  function tratarErrorBloqueante(e) {
    if (!(e instanceof AppApi.ApiError)) throw e;
    if (['init_data_caducado', 'init_data_invalido', 'no_inscrito'].includes(e.code)) return tratarError(e, false);
    if (e.code === 'demasiadas_peticiones') st.pausaHasta = Date.now() + 60000;
    if (e.status === 0) $('#red').hidden = false;
    return false;
  }

  /* Aceptar */
  function abrirAceptar(id) {
    const o = st.E.ofertas.find((v) => v.id === id);
    if (!o) return;
    const hacer = accion();
    hoja(`<div class="eyebrow">Aceptar la oferta #${num(o.id)} de ${arroba(o.autor)}</div>
      <div class="trade-anim" aria-hidden="true"><div class="a">${icono(o.pide.bien, 44)}</div><div class="arrow">⇄</div><div class="b">${icono(o.da.bien, 44)}</div></div>
      <h2>Das ${cant(o.pide)} y recibes ${cant(o.da)}</h2>
      <p>Se mueven las dos partes o ninguna. La operación aparecerá en el Registro con tu nombre.</p>
      <p class="err" role="alert" hidden></p>
      <div class="row-btns"><button class="btn ghost" id="cancelar" type="button">Cancelar</button><button class="btn" id="confirmar" type="button">Confirmar</button></div>`,
    (s) => {
      $('#cancelar', s).onclick = cerrarHoja;
      const ok = $('#confirmar', s);
      ok.onclick = async () => {
        ok.disabled = true;
        try {
          const r = await hacer((clave) => api.aceptar(o.id, clave));
          st.mios.add(r.numero);
          cerrarHoja();
          vibrar('success');
          aviso(`Hecho: recibes ${cant(o.da)}. Operación #${num(r.numero)} en el Registro.`, 'ok', true);
          await refrescar();
          resaltar([o.da.bien, o.pide.bien]);
        } catch (e) {
          mostrarError(s, e);
          if (e.status === 0) { ok.disabled = false; ok.textContent = 'Reintentar'; return; }
          ok.hidden = true;
          $('#cancelar', s).textContent = 'Cerrar';
          refrescar();
        }
      };
    });
  }

  /* Ofrecer y contraofertar */
  function opciones(sel) {
    return st.E.bienes.map((b) => `<option value="${esc(b.inicial)}" ${b.inicial === sel ? 'selected' : ''}>${esc(b.nombre)}</option>`).join('');
  }
  function abrirContraoferta(id) {
    const o = st.E.ofertas.find((v) => v.id === id);
    if (!o) return;
    abrirOfrecer({
      da: { bien: o.pide.bien, cantidad_c: null },
      pide: { bien: o.da.bien, cantidad_c: null },
      destinatario: o.autor,
      titulo: `Contraoferta a ${arroba(o.autor)}`,
      sub: `Pon tus condiciones para la #${num(o.id)}. Va solo para ${arroba(o.autor)} y su oferta sigue abierta.`,
    });
  }
  function abrirOfrecer(pre) {
    pre = pre || {};
    const E = st.E;
    const da0 = pre.da || { bien: (E.inventario[0] || E.bienes[0]).bien || E.bienes[0].inicial, cantidad_c: 100 };
    const falta = encargoBienes(E).find((r) => tengo(r.bien) < r.cantidad_c);
    const pide0 = pre.pide || { bien: falta ? falta.bien : E.bienes.find((b) => b.inicial !== da0.bien).inicial, cantidad_c: 100 };
    const hacer = accion();
    hoja(`<div class="eyebrow">Nueva oferta · caduca a medianoche</div><h2>${pre.titulo || 'Ofrecer'}</h2>
      ${pre.sub ? `<p>${pre.sub}</p>` : ''}
      <div class="field"><label for="fDaQ">Doy</label><input id="fDaQ" inputmode="decimal" autocomplete="off" placeholder="cantidad" value="${da0.cantidad_c != null ? fmtC(da0.bien, da0.cantidad_c) : ''}"><select id="fDaB" aria-label="Bien que das">${opciones(da0.bien)}</select></div>
      <div class="field"><label for="fPideQ">Pido</label><input id="fPideQ" inputmode="decimal" autocomplete="off" placeholder="cantidad" value="${pide0.cantidad_c != null ? fmtC(pide0.bien, pide0.cantidad_c) : ''}"><select id="fPideB" aria-label="Bien que pides">${opciones(pide0.bien)}</select></div>
      <div class="to"><div class="eyebrow">Para</div>
        <div class="seg"><button type="button" data-para="todos" aria-pressed="${pre.destinatario ? 'false' : 'true'}">Todos</button><button type="button" data-para="uno" aria-pressed="${pre.destinatario ? 'true' : 'false'}">Un jugador</button></div>
        <input id="fPara" placeholder="@usuario" autocomplete="off" autocapitalize="off" spellcheck="false" value="${pre.destinatario ? '@' + esc(pre.destinatario) : ''}" ${pre.destinatario ? '' : 'hidden'} aria-label="Usuario al que va dirigida"></div>
      ${DEMO ? '<div><div class="eyebrow" style="margin-bottom:6px">En el bot sería (solo en la demo)</div><div class="cmd" id="fCmd"></div></div>' : ''}
      <p class="err" role="alert" hidden></p>
      <div class="row-btns"><button class="btn ghost" id="cancelar" type="button">Cancelar</button><button class="btn" id="publicar" type="button">Publicar</button></div>`,
    (s) => {
      let para = pre.destinatario ? 'uno' : 'todos';
      const leer = () => ({
        da: { bien: $('#fDaB', s).value, cantidad_c: aCentesimas($('#fDaQ', s).value) },
        pide: { bien: $('#fPideB', s).value, cantidad_c: aCentesimas($('#fPideQ', s).value) },
        destinatario: para === 'uno' ? $('#fPara', s).value.trim().replace(/^@/, '') || null : null,
      });
      const comando = () => {
        if (!$('#fCmd', s)) return;
        const v = leer();
        const n = (x, txt) => `${String(txt).trim() || '?'} ${nombre(x.bien).toLowerCase()}`;
        $('#fCmd', s).textContent = `/ofrecer ${n(v.da, $('#fDaQ', s).value)} por ${n(v.pide, $('#fPideQ', s).value)}${v.destinatario ? ' @' + v.destinatario : ''}`;
      };
      $$('.seg button', s).forEach((b) => {
        b.onclick = () => {
          para = b.dataset.para;
          $$('.seg button', s).forEach((x) => x.setAttribute('aria-pressed', String(x === b)));
          $('#fPara', s).hidden = para !== 'uno';
          if (para === 'uno') $('#fPara', s).focus();
          comando();
        };
      });
      $$('input, select', s).forEach((i) => { i.oninput = comando; });
      comando();
      $('#cancelar', s).onclick = cerrarHoja;
      const pub = $('#publicar', s);
      pub.onclick = async () => {
        const v = leer();
        const err = $('.err', s);
        if (!(v.da.cantidad_c > 0) || !(v.pide.cantidad_c > 0)) { err.textContent = 'Escribe cantidades mayores que 0.'; err.hidden = false; return; }
        if (para === 'uno' && !v.destinatario) { err.textContent = 'Escribe el @usuario o elige «Todos».'; err.hidden = false; return; }
        pub.disabled = true;
        try {
          const r = await hacer((clave) => api.ofrecer(v, clave));
          cerrarHoja();
          vibrar('success');
          aviso(`Oferta #${r.oferta_id} publicada en el Mercado.`, 'ok');
          refrescar();
        } catch (e) {
          mostrarError(s, e);
          pub.disabled = false;
          if (e.status === 0) pub.textContent = 'Reintentar';
        }
      };
    });
  }
  $('#fab').onclick = () => abrirOfrecer();

  /* Retirar */
  async function retirar(id, boton) {
    boton.disabled = true;
    try {
      await accion()((clave) => api.retirar(id, clave));
      st.retiradas.add(id);
      aviso(`Oferta #${id} retirada.`);
      refrescar();
    } catch (e) {
      if (!tratarErrorBloqueante(e)) aviso(e.mensaje, 'error');
      boton.disabled = false;
      refrescar();
    }
  }

  /* Dar */
  function abrirDar() {
    const E = st.E;
    const b0 = (E.inventario[0] || {}).bien || E.bienes[0].inicial;
    const hacer = accion();
    hoja(`<div class="eyebrow">Sin contrapartida · público</div><h2>Dar</h2>
      <div class="field"><label for="dQ">Doy</label><input id="dQ" inputmode="decimal" autocomplete="off" value="1"><select id="dB" aria-label="Bien que das">${opciones(b0)}</select></div>
      <div class="to"><label class="eyebrow" for="dPara">A</label><input id="dPara" placeholder="@usuario" autocomplete="off" autocapitalize="off" spellcheck="false"></div>
      <p class="err" role="alert" hidden></p>
      <div class="row-btns"><button class="btn ghost" id="cancelar" type="button">Cancelar</button><button class="btn" id="revisar" type="button">Revisar</button></div>`,
    (s) => {
      $('#cancelar', s).onclick = cerrarHoja;
      $('#revisar', s).onclick = () => {
        const bien = $('#dB', s).value;
        const c = aCentesimas($('#dQ', s).value);
        const a = $('#dPara', s).value.trim().replace(/^@/, '');
        const err = $('.err', s);
        if (!(c > 0)) { err.textContent = 'Escribe una cantidad mayor que 0.'; err.hidden = false; return; }
        if (!a) { err.textContent = 'Escribe a quién se lo das.'; err.hidden = false; return; }
        const x = { bien, cantidad_c: c };
        s.innerHTML = `<div class="eyebrow">Confirma</div><h2>Das ${cant(x)} a ${arroba(a)}</h2>
          <p>No tiene vuelta atrás. No recibes nada a cambio y quedará en el Registro con tu nombre.</p>
          <p class="err" role="alert" hidden></p>
          <div class="row-btns"><button class="btn ghost" id="cancelar" type="button">Cancelar</button><button class="btn danger" id="dar" type="button">Dar ${cant(x)}</button></div>`;
        $('#cancelar', s).onclick = cerrarHoja;
        const go = $('#dar', s);
        go.focus();
        go.onclick = async () => {
          go.disabled = true;
          try {
            const r = await hacer((clave) => api.dar({ destinatario: a, bien, cantidad_c: c, confirmado: true }, clave));
            st.mios.add(r.numero);
            cerrarHoja();
            vibrar('success');
            aviso(`Has dado ${cant(x)} a ${arroba(a)}. Operación #${num(r.numero)}.`, 'ok', true);
            await refrescar();
            resaltar([bien]);
          } catch (e) {
            mostrarError(s, e);
            if (e.status === 0) { go.disabled = false; go.textContent = 'Reintentar'; return; }
            go.hidden = true;
            $('#cancelar', s).textContent = 'Cerrar';
          }
        };
      };
    });
  }

  function mostrarCierre() {
    const c = st.E.cierre || { dias_cumplidos: 0, papeletas: 0 };
    const n = Number(c.dias_cumplidos), tot = Number(st.E.partida.dias_totales);
    const premio = Number(st.E.partida.premio_sats) > 0;
    hoja(`<div class="eyebrow">Cierre</div><h2>Has cumplido ${num(n)} de ${num(tot)} días</h2>
      <p>${premio ? (n > 0 ? `${textoPapeletas(c.papeletas).replace(/^t/, 'T')}.` : 'No tienes papeletas para el sorteo.') + ' El sorteo se hace en la charla, y no hace falta ir para ganar.' : 'Esta partida no tiene premio.'} La clasificación final está en el Registro.</p>
      <button class="btn wide" id="vale" type="button">Entendido</button>`, (s) => { $('#vale', s).onclick = cerrarHoja; });
  }

  /* ---------- demo ---------- */
  if (DEMO) {
    document.body.classList.add('demo');
    $('#demoBar').hidden = false;
    $('#demoNoche').onclick = async () => {
      const b = $('#demoNoche');
      b.disabled = true;
      const desde = horaDec(ahora());
      const r = await mock.medianoche();
      await refrescar();
      const hasta = horaDec(ahora()) + (r === 'medianoche' ? 24 : 0);
      await cielo.animar(desde, hasta, r === 'medianoche' ? 4200 : 1500);
      pintar();
    };
  }

  if (PISTA) { document.title = escenario().marca; $('#marca').textContent = escenario().marca; cielo.escena(PISTA); }
  (async () => {
    if (SOLO_TELEGRAM) {
      bloquear('Abre la app desde Telegram', 'Esta página solo funciona dentro de Telegram, con el botón del bot o el enlace fijado en el grupo.');
      return;
    }
    if (DEMO) {
      try {
        await cargarScript('../demo/mock.js');
      } catch (e) {
        bloquear('Falta el modo demo', 'El modo demo solo funciona con la carpeta demo/ junto a web/, como en el repositorio.');
        return;
      }
      // En la demo, #aldea elige el escenario y #quieto para a los jugadores inventados (para grabar).
      const marcas = location.hash.slice(1).split(/[,+]/);
      mock = AppMock.crear({ escenario: marcas.includes('aldea') || PISTA === 'aldea' ? 'aldea' : 'marte', vida: !marcas.includes('quieto') });
    }
    api = AppApi.crearCliente({ base: metaApi ? metaApi.content : '/api', initData, mock });
    refrescar();
  })();
})();
