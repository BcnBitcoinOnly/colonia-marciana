/* Servidor de mentira que cumple el contrato del API (v2.0: un encargo por día).
   Solo se usa fuera de Telegram, cuando no hay initData. Todos los datos son ficticios.
   No es el juego: no valida nada que el contrato no diga, y el redondeo del deterioro
   (Math.round) es una suposición; el front usa tras_medianoche_c, así que no depende de él. */
(function (root) {
  'use strict';

  const ESCENARIOS = {
    marte: {
      bienes: [
        { inicial: 'H', nombre: 'Hielo', perecedero: true },
        { inicial: 'M', nombre: 'Musgo', perecedero: false },
        { inicial: 'F', nombre: 'Fibra', perecedero: false },
        { inicial: 'R', nombre: 'Regolito', perecedero: false },
        { inicial: 'E', nombre: 'Esporas', perecedero: false },
        { inicial: 'P', nombre: 'Poliuretano', perecedero: false },
      ],
      textos: { lugar: 'la colonia', jugador: 'colono', jugadores: 'colonos', bienes_colectivo: 'suministros', deterioro: 'se sublima' },
      premio: 30000,
      bloque: 870720,
    },
    aldea: {
      bienes: [
        { inicial: 'L', nombre: 'Leche', perecedero: true },
        { inicial: 'C', nombre: 'Cuerda', perecedero: false },
        { inicial: 'B', nombre: 'Barro', perecedero: false },
        { inicial: 'S', nombre: 'Semillas', perecedero: false },
        { inicial: 'T', nombre: 'Tinte', perecedero: false },
        { inicial: 'R', nombre: 'Resina', perecedero: false },
      ],
      textos: { lugar: 'la aldea', jugador: 'aldeano', jugadores: 'aldeanos', bienes_colectivo: 'provisiones', deterioro: 'se agria' },
      premio: 0,
      bloque: 870720,
    },
  };
  // Los datos de ejemplo están escritos con las iniciales de Marte; la aldea los traduce bien a bien.
  const A_ALDEA = { H: 'L', M: 'C', F: 'B', R: 'S', E: 'T', P: 'R' };
  const YO = 'ana';
  const OTROS = ['bruno', 'carla', 'dani', 'eva', 'fede', 'gala', 'hugo'];
  const HORA = 3600e3;
  const DIA = 24 * HORA;
  const TASA = 10;
  const DIAS = 5;
  const NOCHES = 4;
  const OFERTAS_MAX = 3;      // ofertas abiertas por jugador (v1.3)
  // Eventos de la noche, con iniciales de Marte; la noche 1 ya ha pasado al empezar. El API solo
  // enseña los que ya han pasado (v2: ni el plan ni cuántos hay); el mock tampoco.
  const EVENTOS = { 1: { tipo: 'plaga', bien: 'R' }, 3: { tipo: 'cosecha', bien: 'F' } };
  // v2: un encargo de 12 unidades cada día (el de ana; los demás no lo necesitan en el mock).
  const ENCARGOS = [
    { M: 400, E: 400, P: 400 },
    { F: 600, R: 600 },
    { H: 400, M: 400, E: 400 },
    { P: 600, F: 600 },
    { R: 400, E: 400, M: 400 },
  ];
  // Días cumplidos de los demás, por día cerrado (inventados: el mock no juega por ellos).
  const OTROS_CUMPLEN = [['bruno', 'carla', 'eva'], ['carla', 'eva', 'gala'], ['carla', 'hugo'], ['eva', 'carla', 'bruno'], ['carla']];

  const iso = (ms) => new Date(ms).toISOString().replace(/\.\d{3}Z$/, 'Z');
  const pick = (a) => a[Math.floor(Math.random() * a.length)];

  class Fallo {
    constructor(status, error, mensaje) {
      this.status = status;
      this.error = error;
      this.mensaje = mensaje;
    }
  }
  const fallo = (status, error, mensaje) => {
    throw new Fallo(status, error, mensaje);
  };

  async function sha256(txt) {
    const buf = await root.crypto.subtle.digest('SHA-256', new TextEncoder().encode(txt));
    return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, '0')).join('');
  }

  function crear(opts) {
    opts = opts || {};
    const escenario = ESCENARIOS[opts.escenario] ? opts.escenario : 'marte';
    const ESC = ESCENARIOS[escenario];
    const BIENES = ESC.bienes;
    const PERECEDERO = BIENES.find((b) => b.perecedero).inicial;
    const tr = (i) => (escenario === 'aldea' ? A_ALDEA[i] : i);
    const bien = (i) => BIENES.find((b) => b.inicial === i);
    const fmt = (i, c) => {
      const n = c / 100;
      return (bien(i).perecedero ? n.toFixed(2) : String(n)).replace('.', ',');
    };
    const cant = (x) => `${fmt(x.bien, x.cantidad_c)} ${bien(x.bien).nombre}`;
    const s = {
      reloj: Date.parse('2026-11-03T13:32:00Z'),
      realBase: Date.now(),
      estado: 'en_juego',
      dia: 2,
      noches: 1,
      proxima: Date.parse('2026-11-03T23:00:00Z'),
      ultimaNoche: Date.parse('2026-11-02T23:00:00Z'),
      arranque: Date.parse('2026-11-02T09:00:00Z'),
      cierre: Date.parse('2026-11-06T21:00:00Z'),
      premio: ESC.premio,
      bloque: ESC.bloque,
      saldos: {
        ana: { H: 600, F: 800, R: 400 },
        bruno: { M: 800, R: 200, F: 200, P: 200 },
        carla: { H: 840, E: 600, M: 200 },
        dani: { F: 400, P: 600, R: 600 },
        eva: { P: 400, M: 400, E: 200, H: 300 },
        fede: { E: 600, R: 400, F: 600 },
        gala: { M: 400, H: 760, P: 200, E: 200 },
        hugo: { R: 600, F: 400, E: 400, M: 200 },
      },
      encargos: ENCARGOS.map((e) => ({ ...e })),
      cumplidos: { [YO]: [true] },   // día 1 ya cerrado al empezar: ana lo cumplió
      eventos: [],
      ofertas: [],
      sigOferta: 18,
      registro: [],
      genesis: '',
      dias: [],
      idem: new Map(),
    };

    const traducirClaves = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [tr(k), v]));
    for (const who of Object.keys(s.saldos)) s.saldos[who] = traducirClaves(s.saldos[who]);
    s.encargos = s.encargos.map(traducirClaves);
    for (const who of OTROS) s.cumplidos[who] = [OTROS_CUMPLEN[0].includes(who)];
    s.eventos.push({ noche: 1, tipo: EVENTOS[1].tipo, bien: tr(EVENTOS[1].bien) });

    const ahora = () => s.reloj + (Date.now() - s.realBase);
    const saldo = (who, i) => s.saldos[who][i] || 0;

    const oferta = (id, autor, da, pide, destinatario, creada) => ({
      id, autor, da, pide, destinatario, creada: Date.parse(creada), estado: 'abierta', cerrada: null, motivo: null,
    });
    s.ofertas.push(
      { ...oferta(9, 'ana', { bien: 'R', cantidad_c: 200 }, { bien: 'M', cantidad_c: 100 }, null, '2026-11-03T07:30:00Z'),
        estado: 'fallida', cerrada: Date.parse('2026-11-03T08:02:11Z'), motivo: 'saldo insuficiente del autor' },
      oferta(11, 'eva', { bien: 'P', cantidad_c: 100 }, { bien: 'H', cantidad_c: 200 }, null, '2026-11-03T08:12:40Z'),
      oferta(13, 'hugo', { bien: 'R', cantidad_c: 200 }, { bien: 'M', cantidad_c: 100 }, 'fede', '2026-11-03T09:58:02Z'),
      oferta(14, 'bruno', { bien: 'M', cantidad_c: 100 }, { bien: 'F', cantidad_c: 100 }, null, '2026-11-03T10:05:12Z'),
      oferta(15, 'ana', { bien: 'H', cantidad_c: 150 }, { bien: 'E', cantidad_c: 100 }, 'carla', '2026-11-03T11:20:40Z'),
      oferta(16, 'carla', { bien: 'M', cantidad_c: 100 }, { bien: 'H', cantidad_c: 300 }, null, '2026-11-03T12:15:09Z'),
      oferta(17, 'gala', { bien: 'H', cantidad_c: 200 }, { bien: 'P', cantidad_c: 100 }, null, '2026-11-03T12:48:31Z'),
    );
    s.ofertas.forEach((o) => { o.da.bien = tr(o.da.bien); o.pide.bien = tr(o.pide.bien); });

    const op = (dia, ts, tipo, de, a, da, recibe, oferta_id) => ({ dia, ts, tipo, de, a, da, recibe, oferta_id });
    const x = (b, cantidad_c) => ({ bien: tr(b), cantidad_c });
    [
      op(1, '2026-11-02T09:41:10Z', 'INTERCAMBIO', 'bruno', 'hugo', x('F', 100), x('M', 100), 2),
      op(1, '2026-11-02T11:03:44Z', 'INTERCAMBIO', 'dani', 'eva', x('P', 100), x('H', 200), 3),
      op(1, '2026-11-02T15:27:02Z', 'INTERCAMBIO', 'ana', 'gala', x('R', 100), x('H', 200), 5),
      op(1, '2026-11-02T18:55:37Z', 'TRANSFERENCIA', 'eva', 'fede', x('E', 100), null, null),
      op(1, '2026-11-02T20:12:19Z', 'INTERCAMBIO', 'hugo', 'carla', x('E', 100), x('R', 100), 8),
      op(2, '2026-11-03T08:48:55Z', 'INTERCAMBIO', 'fede', 'dani', x('F', 200), x('P', 100), 10),
      op(2, '2026-11-03T09:41:03Z', 'INTERCAMBIO', 'bruno', 'carla', x('R', 100), x('H', 120), 12),
      op(2, '2026-11-03T12:02:51Z', 'TRANSFERENCIA', 'dani', 'ana', x('F', 100), null, null),
    ].forEach((e, i) => {
      const { dia, ...pub } = e;
      s.registro.push({ numero: i + 1, ...pub, _dia: dia });
    });

    const csv = (d) =>
      s.registro
        .filter((r) => r._dia === d)
        .map((r) => [r.numero, r.ts, r.tipo, r.de || '', r.a, r.da.bien, r.da.cantidad_c,
          r.recibe ? r.recibe.bien : '', r.recibe ? r.recibe.cantidad_c : ''].join(','))
        .join('\n');
    const ultimoHash = () => (s.dias.length ? s.dias[s.dias.length - 1].hash : s.genesis);
    async function encadenar(d) {
      s.dias.push({ dia: d, hash: await sha256(ultimoHash() + csv(d)) });
    }

    const listo = (async () => {
      s.genesis = await sha256('demo|genesis|sal-ficticia');
      await encadenar(1);
    })();

    /* ---------- validación, como la describe el contrato ---------- */
    function enJuego() {
      if (s.estado !== 'en_juego') {
        fallo(409, 'partida_no_en_juego', s.estado === 'cerrada'
          ? 'La partida está cerrada. Ya no se puede comerciar.'
          : `La partida no está en juego (${s.estado}).`);
      }
    }
    function cantidad(v, campo) {
      if (!v || typeof v !== 'object' || typeof v.bien !== 'string' || !Number.isInteger(v.cantidad_c)) {
        fallo(400, 'peticion_invalida', `Falta «${campo}» o no tiene la forma { bien, cantidad_c }.`);
      }
      const b = bien(v.bien);
      if (!b) fallo(400, 'bien_desconocido', `No hay ningún bien «${v.bien}». Los bienes son: ${BIENES.map((x) => x.nombre).join(', ')}.`);
      if (v.cantidad_c <= 0 || (!b.perecedero && v.cantidad_c % 100 !== 0)) {
        fallo(400, 'cantidad_invalida', b.perecedero
          ? `La cantidad de ${b.nombre} tiene que ser mayor que 0.`
          : `La cantidad de ${b.nombre} tiene que ser un número entero mayor que 0.`);
      }
      return { bien: v.bien, cantidad_c: v.cantidad_c };
    }
    function usuario(u) {
      if (u == null) return null;
      if (typeof u !== 'string') fallo(400, 'peticion_invalida', 'El destinatario tiene que ser un @usuario.');
      u = u.replace(/^@/, '').trim().toLowerCase();
      if (!u) return null;
      if (u === YO) fallo(400, 'a_ti_mismo', 'No puedes dirigirte a ti mismo.');
      if (!OTROS.includes(u)) fallo(404, 'usuario_no_existe', `@${u} no está inscrito en la partida.`);
      return u;
    }
    function cerrar(o, estado, motivo) {
      o.estado = estado;
      o.cerrada = ahora();
      o.motivo = motivo || null;
    }
    function mover(de, a, v) {
      s.saldos[de][v.bien] = saldo(de, v.bien) - v.cantidad_c;
      s.saldos[a][v.bien] = saldo(a, v.bien) + v.cantidad_c;
    }
    function anotar(e) {
      const numero = s.registro.length + 1;
      s.registro.push({ numero, ts: iso(ahora()), ...e, _dia: s.dia });
      return numero;
    }

    /* ---------- operaciones ---------- */
    // v1.2: una oferta dirigida solo existe para su autor y su destinatario.
    const visible = (o, quien) => !o.destinatario || o.autor === quien || o.destinatario === quien;
    const abiertasDe = (quien) => s.ofertas.filter((o) => o.estado === 'abierta' && o.autor === quien).length;

    function ofrecer(body, quien) {
      if (!body || typeof body !== 'object') fallo(400, 'peticion_invalida', 'Falta el cuerpo de la petición.');
      const da = cantidad(body.da, 'da');
      const pide = cantidad(body.pide, 'pide');
      if (da.bien === pide.bien) fallo(400, 'mismo_bien', 'No puedes ofrecer un bien por el mismo bien.');
      const destinatario = quien === YO ? usuario(body.destinatario) : body.destinatario || null;
      enJuego();
      if (abiertasDe(quien) >= OFERTAS_MAX) {
        fallo(409, 'demasiadas_ofertas', `Ya tienes ${OFERTAS_MAX} ofertas abiertas, el máximo. Retira alguna para publicar otra.`);
      }
      const id = s.sigOferta++;
      s.ofertas.push({ id, autor: quien, da, pide, destinatario, creada: ahora(), estado: 'abierta', cerrada: null, motivo: null });
      return id;
    }
    function aceptar(id, quien) {
      enJuego();
      const o = s.ofertas.find((v) => v.id === id);
      if (!o || !visible(o, quien)) fallo(404, 'oferta_no_existe', `No hay ninguna oferta #${id}.`);
      if (o.estado !== 'abierta') fallo(409, 'oferta_no_abierta', `La oferta #${id} ya no está abierta (${o.estado}).`);
      if (o.autor === quien) fallo(409, 'oferta_propia', 'No puedes aceptar tu propia oferta. Si ya no la quieres, retírala.');
      const tengo = saldo(quien, o.pide.bien);
      if (tengo < o.pide.cantidad_c) {
        fallo(409, 'saldo_insuficiente',
          `Te falta ${fmt(o.pide.bien, o.pide.cantidad_c - tengo)} ${bien(o.pide.bien).nombre}: la oferta pide ${cant(o.pide)} y tienes ${fmt(o.pide.bien, tengo)}. La oferta sigue abierta.`);
      }
      if (saldo(o.autor, o.da.bien) < o.da.cantidad_c) {
        cerrar(o, 'fallida', 'saldo insuficiente del autor');
        fallo(409, 'autor_sin_saldo', `@${o.autor} ya no tiene ${cant(o.da)}. La oferta #${id} se ha cerrado sin intercambio.`);
      }
      mover(o.autor, quien, o.da);
      mover(quien, o.autor, o.pide);
      cerrar(o, 'aceptada');
      return anotar({ tipo: 'INTERCAMBIO', de: o.autor, a: quien, da: o.da, recibe: o.pide, oferta_id: o.id });
    }
    function retirar(id) {
      enJuego();
      const o = s.ofertas.find((v) => v.id === id);
      if (!o || !visible(o, YO)) fallo(404, 'oferta_no_existe', `No hay ninguna oferta #${id}.`);
      if (o.autor !== YO) fallo(403, 'no_es_tuya', `La oferta #${id} es de @${o.autor}. Solo puede retirarla su autor.`);
      if (o.estado !== 'abierta') fallo(409, 'oferta_no_abierta', `La oferta #${id} ya no está abierta (${o.estado}).`);
      cerrar(o, 'cancelada');
      return { oferta_id: id, estado: 'cancelada' };
    }
    function dar(body) {
      if (!body || typeof body !== 'object') fallo(400, 'peticion_invalida', 'Falta el cuerpo de la petición.');
      if (body.confirmado !== true) fallo(400, 'falta_confirmacion', 'Dar no tiene vuelta atrás: hay que confirmarlo antes.');
      const v = cantidad({ bien: body.bien, cantidad_c: body.cantidad_c }, 'bien y cantidad_c');
      const a = usuario(body.destinatario);
      if (!a) fallo(400, 'peticion_invalida', 'Falta el destinatario.');
      enJuego();
      const tengo = saldo(YO, v.bien);
      if (tengo < v.cantidad_c) {
        fallo(409, 'saldo_insuficiente', `No tienes ${cant(v)}: tienes ${fmt(v.bien, tengo)}. No se ha dado nada.`);
      }
      mover(YO, a, v);
      return anotar({ tipo: 'TRANSFERENCIA', de: YO, a, da: v, recibe: null, oferta_id: null });
    }

    // Días seguidos cumplidos hasta el último día cerrado.
    function racha(who) {
      let n = 0;
      for (const c of s.cumplidos[who].slice().reverse()) { if (!c) break; n += 1; }
      return n;
    }
    // Como el Registro (v2): por días cumplidos, de más a menos, sin puesto; solo quien lleva alguno;
    // racha solo desde 2. Dentro de cada grupo, en el orden de inscripción (aquí, ana y luego OTROS).
    function clasificacion() {
      const grupos = new Map();
      for (const who of [YO, ...OTROS]) {
        const d = s.cumplidos[who].filter(Boolean).length;
        if (!d) continue;
        if (!grupos.has(d)) grupos.set(d, []);
        const r = racha(who);
        grupos.get(d).push({ usuario: who, racha: r >= 2 ? r : null });
      }
      return [...grupos.keys()].sort((a, b) => b - a).map((d) => ({ dias: d, jugadores: grupos.get(d) }));
    }
    const cumple = (who, enc) => Object.entries(enc).every(([b, c]) => saldo(who, b) >= c);
    // Entrega del día d (1..5): todo o nada. Solo la de ana mueve bienes; las de los demás son inventadas.
    function entregar(d) {
      const enc = s.encargos[d - 1];
      const ok = cumple(YO, enc);
      if (ok) for (const [b, c] of Object.entries(enc)) s.saldos[YO][b] = saldo(YO, b) - c;
      s.cumplidos[YO].push(ok);
      for (const who of OTROS) s.cumplidos[who].push((OTROS_CUMPLEN[d - 1] || []).includes(who));
    }

    function estado(desde) {
      const mostrar = s.estado !== 'inscripcion' && s.estado !== 'generada';
      const p = {
        escenario,
        estado: s.estado,
        dia: s.dia,
        dias_totales: DIAS,
        medianoches_pasadas: s.noches,
        medianoches_totales: NOCHES,
        proxima_medianoche: s.proxima && (s.estado === 'en_juego' || s.estado === 'pausada') ? iso(s.proxima) : null,
        arranque: iso(s.arranque),
        cierre: iso(s.cierre),
        tasa_perecedero_pct: TASA,
        premio_sats: s.premio,
        ofertas_abiertas_max: OFERTAS_MAX,
      };
      const cerrados = s.cumplidos[YO].length;
      const out = {
        version: 2,
        ahora: iso(ahora()),
        partida: p,
        escenario_textos: { ...ESC.textos },
        bienes: BIENES.map((b) => ({ ...b })),
        yo: { usuario: YO },
        inventario: !mostrar ? [] : BIENES.filter((b) => saldo(YO, b.inicial) > 0).map((b) => {
          const c = saldo(YO, b.inicial);
          const v = { bien: b.inicial, cantidad_c: c };
          if (b.perecedero && p.proxima_medianoche) v.tras_medianoche_c = Math.round((c * (100 - TASA)) / 100);
          return v;
        }),
        encargo: !mostrar || s.estado === 'cerrada' ? null : {
          dia: s.dia,
          entrega: s.dia >= DIAS ? 'cierre' : 'medianoche',
          bienes: BIENES.filter((b) => b.inicial in s.encargos[s.dia - 1])
            .map((b) => ({ bien: b.inicial, cantidad_c: s.encargos[s.dia - 1][b.inicial] })),
        },
        ofertas: s.ofertas
          .filter((o) => o.estado === 'abierta' && visible(o, YO))
          .sort((a, b) => a.id - b.id)
          .map((o) => ({
            id: o.id, autor: o.autor, da: { ...o.da }, pide: { ...o.pide }, destinatario: o.destinatario,
            mia: o.autor === YO, para_mi: o.destinatario === YO, creada: iso(o.creada),
          })),
        mis_ofertas_cerradas: s.ofertas
          .filter((o) => o.autor === YO && o.estado !== 'abierta' && o.cerrada >= s.ultimaNoche)
          .sort((a, b) => b.cerrada - a.cerrada)
          .map((o) => ({ id: o.id, estado: o.estado, motivo: o.motivo, cerrada: iso(o.cerrada) })),
        registro: s.registro
          .filter((r) => desde == null || r.numero > desde)
          .map(({ _dia, ...r }) => JSON.parse(JSON.stringify(r))),
        hashes: { genesis: s.genesis, dias: s.dias.map((d) => ({ ...d })) },
        eventos: s.eventos.map((e) => ({ ...e })),
        mis_dias: !mostrar ? { dias: [], cumplidos: 0, racha: 0 } : {
          dias: s.cumplidos[YO].map((c, i) => ({ dia: i + 1, cumplido: c })),
          cumplidos: s.cumplidos[YO].filter(Boolean).length,
          racha: racha(YO),
        },
        clasificacion: { tras_dia: mostrar ? cerrados : 0, grupos: mostrar ? clasificacion() : [] },
        sorteo: mostrar ? { bloque: s.bloque } : null,
      };
      if (s.estado === 'cerrada') {
        const n = out.mis_dias.cumplidos;
        out.cierre = { dias_cumplidos: n, papeletas: n };
      }
      return out;
    }

    function ruta(method, url, body) {
      const u = new URL(url, 'http://demo');
      const p = u.pathname.replace(/\/+$/, '');
      let m;
      if (method === 'GET' && p === '/api/estado') {
        const d = u.searchParams.get('registro_desde');
        return { status: 200, body: estado(d == null ? null : Number(d)) };
      }
      if (method === 'POST' && p === '/api/ofertas') return { status: 201, body: { oferta_id: ofrecer(body, YO) } };
      if (method === 'POST' && (m = p.match(/^\/api\/ofertas\/(\d+)\/aceptar$/))) {
        return { status: 200, body: { numero: aceptar(Number(m[1]), YO) } };
      }
      if (method === 'DELETE' && (m = p.match(/^\/api\/ofertas\/(\d+)$/))) return { status: 200, body: retirar(Number(m[1])) };
      if (method === 'POST' && p === '/api/dar') return { status: 200, body: { numero: dar(body) } };
      return fallo(404, 'ruta_no_existe', `${method} ${p} no existe.`);
    }

    async function handle(method, url, body, headers) {
      await listo;
      const clave = headers && headers['Idempotency-Key'];
      if (method !== 'GET' && clave && s.idem.has(clave)) return JSON.parse(s.idem.get(clave));
      let res;
      try {
        res = ruta(method, url, body);
      } catch (e) {
        if (!(e instanceof Fallo)) throw e;
        res = { status: e.status, body: { error: e.error, mensaje: e.mensaje } };
      }
      if (method !== 'GET' && clave) s.idem.set(clave, JSON.stringify(res));
      return JSON.parse(JSON.stringify(res));
    }

    /* Medianoche o cierre, a demanda (solo existe en la demo). */
    async function medianoche() {
      await listo;
      if (s.estado !== 'en_juego') return s.estado;
      const d = s.dia;
      const noche = d >= DIAS ? s.cierre : s.proxima;
      s.ofertas.forEach((o) => { if (o.estado === 'abierta') Object.assign(o, { estado: 'caducada', cerrada: noche, motivo: null }); });
      s.ultimaNoche = noche;
      entregar(d);
      await encadenar(d);
      if (d >= DIAS) {
        s.estado = 'cerrada';
        s.reloj = s.cierre;
        s.realBase = Date.now();
        return 'cerrada';
      }
      for (const who of Object.keys(s.saldos)) {
        const c = saldo(who, PERECEDERO);
        if (c) s.saldos[who][PERECEDERO] = Math.round((c * (100 - TASA)) / 100);
      }
      // Reposición (v2): la colonia repone lo consumido y lo reparte. En el mock, ana recibe 2 unidades
      // de algo que no está en su encargo de mañana; los demás, 1 de algo al azar. Es ilustrativo:
      // el reparto de verdad lo hace el servidor, y el front solo ve el inventario.
      const manana = s.encargos[d];
      const fuera = BIENES.filter((b) => !b.perecedero && !(b.inicial in manana)).map((b) => b.inicial);
      for (const who of Object.keys(s.saldos)) {
        const i = who === YO ? fuera[(d - 1) % fuera.length] : pick(BIENES.filter((b) => !b.perecedero)).inicial;
        s.saldos[who][i] = saldo(who, i) + (who === YO ? 200 : 100);
      }
      // Evento de la noche: plaga (un tercio, en unidades enteras hacia abajo) o buena cosecha (+1).
      const ev = EVENTOS[d];
      if (ev) {
        const b = tr(ev.bien);
        for (const who of Object.keys(s.saldos)) {
          const c = saldo(who, b);
          s.saldos[who][b] = ev.tipo === 'plaga' ? c - Math.floor(c / 100 / 3) * 100 : c + 100;
        }
        s.eventos.push({ noche: d, tipo: ev.tipo, bien: b });
      }
      s.reloj = s.proxima + 9 * HORA;
      s.realBase = Date.now();
      s.dia += 1;
      s.noches += 1;
      s.proxima = s.noches < NOCHES ? s.proxima + DIA : null;
      return 'medianoche';
    }

    /* Los demás jugadores publican y aceptan ofertas de vez en cuando. */
    function vida() {
      if (s.estado !== 'en_juego') return;
      const abiertas = s.ofertas.filter((o) => o.estado === 'abierta');
      try {
        if (Math.random() < 0.45 && abiertas.filter((o) => o.autor !== YO).length < 9) {
          const autor = pick(OTROS);
          const tiene = Object.keys(s.saldos[autor]).filter((i) => saldo(autor, i) >= 100);
          if (!tiene.length) return;
          const da = pick(tiene);
          let pide = pick(BIENES).inicial;
          while (pide === da) pide = pick(BIENES).inicial;
          const q = (i) => (bien(i).perecedero ? 100 + Math.floor(Math.random() * 15) * 10 : 100 * (1 + Math.floor(Math.random() * 2)));
          const r = Math.random();
          const destinatario = r < 0.1 ? YO : r < 0.25 ? pick(OTROS.filter((v) => v !== autor)) : null;
          ofrecer({ da: { bien: da, cantidad_c: Math.min(q(da), saldo(autor, da) - (saldo(autor, da) % (bien(da).perecedero ? 1 : 100))) },
            pide: { bien: pide, cantidad_c: q(pide) }, destinatario }, autor);
        } else {
          const o = pick(abiertas);
          if (!o) return;
          const quien = OTROS.filter((v) => v !== o.autor && (!o.destinatario || o.destinatario === v) &&
            saldo(v, o.pide.bien) >= o.pide.cantidad_c);
          if (quien.length) aceptar(o.id, pick(quien));
        }
      } catch (e) {
        if (!(e instanceof Fallo)) throw e;
      }
    }
    if (opts.vida !== false) setInterval(vida, opts.cadencia || 14000);

    return { handle, medianoche, vida, listo, _interno: s };
  }

  root.AppMock = { crear };
})(typeof window !== 'undefined' ? window : globalThis);
