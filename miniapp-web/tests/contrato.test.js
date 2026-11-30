// Comprueba que el servidor de mentira y el cliente cumplen el contrato v2.0.
// Si el mock se desvía del contrato, el front se estaría probando contra otra cosa.
// Ejecutar: node --test tests/
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
require('../demo/mock.js');
require('../web/api.js');

const nuevo = () => {
  const mock = globalThis.AppMock.crear({ vida: false });
  const api = globalThis.AppApi.crearCliente({ mock, latencia: 0 });
  return { mock, api };
};
const codigo = async (p) => {
  try { await p; } catch (e) { return [e.status, e.code, e.mensaje]; }
  assert.fail('se esperaba un error');
};

test('estado: forma y reglas del contrato', async () => {
  const { api } = nuevo();
  const E = await api.estado();
  assert.equal(E.version, 2);
  assert.match(E.ahora, /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/);
  for (const k of ['escenario', 'estado', 'dia', 'dias_totales', 'medianoches_pasadas', 'medianoches_totales', 'proxima_medianoche', 'arranque', 'cierre', 'tasa_perecedero_pct', 'premio_sats']) {
    assert.ok(k in E.partida, k);
  }
  assert.equal(E.bienes.length, 6);
  assert.equal(E.bienes.filter((b) => b.perecedero).length, 1);
  assert.deepEqual(E.yo, { usuario: 'ana' });
  assert.ok(E.inventario.every((x) => x.cantidad_c > 0 && Number.isInteger(x.cantidad_c)));
  const H = E.inventario.find((x) => x.bien === 'H');
  assert.equal(H.tras_medianoche_c, 540);
  assert.ok(E.inventario.filter((x) => x.bien !== 'H').every((x) => !('tras_medianoche_c' in x)));
  const ids = E.ofertas.map((o) => o.id);
  assert.deepEqual(ids, [...ids].sort((a, b) => a - b), 'ofertas por id ascendente');
  assert.equal(E.ofertas.find((o) => o.id === 15).mia, true);
  assert.deepEqual(E.registro.map((r) => r.numero), [1, 2, 3, 4, 5, 6, 7, 8]);
  assert.ok(E.registro.every((r) => !('_dia' in r)));
  assert.match(E.hashes.genesis, /^[0-9a-f]{64}$/);
  assert.equal(E.hashes.dias.length, 1);
  assert.ok(!('cierre' in E));
  // v2
  assert.ok(!('ingreso_diario' in E.partida));
  assert.deepEqual(Object.keys(E.encargo).sort(), ['bienes', 'dia', 'entrega']);
  assert.equal(E.encargo.dia, E.partida.dia);
  assert.equal(E.encargo.entrega, 'medianoche');
  assert.deepEqual(E.mis_dias, { dias: [{ dia: 1, cumplido: true }], cumplidos: 1, racha: 1 });
  assert.equal(E.clasificacion.tras_dia, 1);
  assert.deepEqual(E.sorteo, { bloque: 870720 });
  // v1.1
  assert.equal(E.partida.arranque, '2026-11-02T09:00:00Z');
  assert.ok(Number.isInteger(E.partida.premio_sats));
  assert.equal(typeof E.escenario_textos.deterioro, 'string');
  assert.deepEqual(E.mis_ofertas_cerradas.map((c) => [c.id, c.estado]), [[9, 'fallida']]);
  assert.match(E.hashes.dias[0].hash, /^[0-9a-f]{64}$/);
});

test('mis_ofertas_cerradas: solo las mías, desde la última medianoche, la más reciente primero', async () => {
  const { api, mock } = nuevo();
  await api.retirar(15);
  let E = await api.estado();
  assert.deepEqual(E.mis_ofertas_cerradas.map((c) => [c.id, c.estado]), [[15, 'cancelada'], [9, 'fallida']]);
  assert.ok(E.mis_ofertas_cerradas.every((c) => /Z$/.test(c.cerrada)));
  await api.ofrecer({ da: { bien: 'F', cantidad_c: 100 }, pide: { bien: 'M', cantidad_c: 100 } });
  await mock.medianoche();
  E = await api.estado();
  assert.deepEqual(E.mis_ofertas_cerradas.map((c) => c.estado), ['caducada'], 'tras la medianoche solo queda la que caducó en ella');
});

test('estado?registro_desde solo trae lo nuevo', async () => {
  const { api } = nuevo();
  const E = await api.estado(6);
  assert.deepEqual(E.registro.map((r) => r.numero), [7, 8]);
});

test('ofrecer: valida como dice la tabla de errores', async () => {
  const { api } = nuevo();
  const ok = { da: { bien: 'F', cantidad_c: 100 }, pide: { bien: 'M', cantidad_c: 100 } };
  assert.deepEqual((await codigo(api.ofrecer({ ...ok, pide: { bien: 'F', cantidad_c: 100 } }))).slice(0, 2), [400, 'mismo_bien']);
  assert.deepEqual((await codigo(api.ofrecer({ ...ok, pide: { bien: 'Z', cantidad_c: 100 } }))).slice(0, 2), [400, 'bien_desconocido']);
  assert.deepEqual((await codigo(api.ofrecer({ ...ok, da: { bien: 'F', cantidad_c: 150 } }))).slice(0, 2), [400, 'cantidad_invalida']);
  assert.deepEqual((await codigo(api.ofrecer({ ...ok, da: { bien: 'F', cantidad_c: 0 } }))).slice(0, 2), [400, 'cantidad_invalida']);
  assert.deepEqual((await codigo(api.ofrecer({ ...ok, destinatario: 'ana' }))).slice(0, 2), [400, 'a_ti_mismo']);
  assert.deepEqual((await codigo(api.ofrecer({ ...ok, destinatario: 'nadie' }))).slice(0, 2), [404, 'usuario_no_existe']);
  assert.deepEqual((await codigo(api.ofrecer({ da: ok.da }))).slice(0, 2), [400, 'peticion_invalida']);
  // El perecedero admite centésimas sueltas; publicar no comprueba saldo (D6).
  const r = await api.ofrecer({ da: { bien: 'H', cantidad_c: 999 }, pide: { bien: 'M', cantidad_c: 100 }, destinatario: 'carla' });
  const E = await api.estado();
  const o = E.ofertas.find((x) => x.id === r.oferta_id);
  assert.equal(o.destinatario, 'carla');
  assert.equal(o.mia, true);
});

test('aceptar: atómico y con los errores del contrato', async () => {
  const { api, mock } = nuevo();
  assert.deepEqual((await codigo(api.aceptar(15))).slice(0, 2), [409, 'oferta_propia']);
  assert.deepEqual((await codigo(api.aceptar(13))).slice(0, 2), [404, 'oferta_no_existe'], 'v1.2: dirigida a otro = no existe');
  assert.deepEqual((await codigo(api.aceptar(999))).slice(0, 2), [404, 'oferta_no_existe']);
  const [st, code, msg] = await codigo(api.aceptar(17)); // pide Poliuretano y no tengo
  assert.equal(st, 409); assert.equal(code, 'saldo_insuficiente'); assert.match(msg, /sigue abierta/);
  assert.ok((await api.estado()).ofertas.some((o) => o.id === 17), 'sigue abierta');

  const r = await api.aceptar(14); // bruno da 1 Musgo y pide 1 Fibra
  assert.equal(r.numero, 9);
  const E = await api.estado();
  assert.equal(E.inventario.find((x) => x.bien === 'M').cantidad_c, 100);
  assert.equal(E.inventario.find((x) => x.bien === 'F').cantidad_c, 700);
  const op = E.registro.find((x) => x.numero === 9);
  assert.deepEqual([op.tipo, op.de, op.a, op.da.bien, op.recibe.bien, op.oferta_id], ['INTERCAMBIO', 'bruno', 'ana', 'M', 'F', 14]);
  assert.deepEqual((await codigo(api.aceptar(14))).slice(0, 2), [409, 'oferta_no_abierta']);

  mock._interno.saldos.carla.M = 0; // carla ya no tiene lo que ofrecía en la #16
  assert.deepEqual((await codigo(api.aceptar(16))).slice(0, 2), [409, 'autor_sin_saldo']);
  assert.ok(!(await api.estado()).ofertas.some((o) => o.id === 16), 'cerrada como fallida');
});

test('retirar solo lo propio', async () => {
  const { api } = nuevo();
  assert.deepEqual((await codigo(api.retirar(14))).slice(0, 2), [403, 'no_es_tuya']);
  assert.deepEqual(await api.retirar(15), { oferta_id: 15, estado: 'cancelada' });
  assert.deepEqual((await codigo(api.retirar(15))).slice(0, 2), [409, 'oferta_no_abierta']);
});

test('dar exige confirmación y saldo', async () => {
  const { api } = nuevo();
  assert.deepEqual((await codigo(api.dar({ destinatario: 'carla', bien: 'F', cantidad_c: 100 }))).slice(0, 2), [400, 'falta_confirmacion']);
  assert.deepEqual((await codigo(api.dar({ destinatario: 'carla', bien: 'P', cantidad_c: 100, confirmado: true }))).slice(0, 2), [409, 'saldo_insuficiente']);
  const r = await api.dar({ destinatario: 'carla', bien: 'F', cantidad_c: 100, confirmado: true });
  const op = (await api.estado(r.numero - 1)).registro[0];
  assert.deepEqual([op.tipo, op.de, op.a, op.recibe, op.oferta_id], ['TRANSFERENCIA', 'ana', 'carla', null, null]);
});

test('Idempotency-Key: la segunda vez devuelve lo mismo sin repetir', async () => {
  const { api } = nuevo();
  const body = { da: { bien: 'F', cantidad_c: 100 }, pide: { bien: 'M', cantidad_c: 100 } };
  const a = await api.ofrecer(body, 'k-1');
  const b = await api.ofrecer(body, 'k-1');
  assert.deepEqual(a, b);
  const E = await api.estado();
  assert.equal(E.ofertas.filter((o) => o.mia).length, 2); // la #15 de ejemplo y esta, no tres
});

test('accion(): conserva la clave solo si no hubo respuesta', async () => {
  const { accion, ApiError } = globalThis.AppApi;
  const hacer = accion();
  const claves = [];
  await assert.rejects(hacer(async (k) => { claves.push(k); throw new ApiError(0, 'sin_conexion', 'x'); }));
  await hacer(async (k) => { claves.push(k); return 1; });
  await hacer(async (k) => { claves.push(k); return 1; });
  assert.equal(claves[0], claves[1], 'reintento tras corte: misma clave');
  assert.notEqual(claves[1], claves[2], 'acción nueva: clave nueva');
});

test('medianoches y cierre', async () => {
  const { api, mock } = nuevo();
  assert.equal(await mock.medianoche(), 'medianoche');
  let E = await api.estado();
  assert.equal(E.partida.dia, 3);
  assert.equal(E.partida.medianoches_pasadas, 2);
  assert.equal(E.inventario.find((x) => x.bien === 'H').cantidad_c, 540);
  assert.equal(E.ofertas.length, 0, 'las ofertas caducan');
  assert.equal(E.hashes.dias.length, 2);
  assert.equal(E.partida.proxima_medianoche, '2026-11-04T23:00:00Z');
  await mock.medianoche();
  await mock.medianoche();
  E = await api.estado();
  assert.equal(E.partida.dia, 5);
  assert.equal(E.partida.proxima_medianoche, null);
  assert.ok(!('tras_medianoche_c' in E.inventario.find((x) => x.bien === 'H')), 'sin medianoche siguiente no hay tras_medianoche_c');
  assert.equal(await mock.medianoche(), 'cerrada');
  E = await api.estado();
  assert.equal(E.partida.estado, 'cerrada');
  assert.deepEqual(Object.keys(E.cierre).sort(), ['dias_cumplidos', 'papeletas']);
  assert.equal(E.cierre.papeletas, E.cierre.dias_cumplidos);
  assert.equal(E.encargo, null, 'v2: con la partida cerrada no hay encargo');
  assert.equal(E.mis_dias.dias.length, 5, 'el día 5 se entrega al cierre');
  assert.equal(E.hashes.dias.length, 5);
  assert.equal(E.partida.proxima_medianoche, null);
  assert.deepEqual((await codigo(api.ofrecer({ da: { bien: 'F', cantidad_c: 100 }, pide: { bien: 'M', cantidad_c: 100 } }))).slice(0, 2), [409, 'partida_no_en_juego']);
});

test('escenario aldea: mismos datos con los bienes de la aldea', async () => {
  const mock = globalThis.AppMock.crear({ vida: false, escenario: 'aldea' });
  const api = globalThis.AppApi.crearCliente({ mock, latencia: 0 });
  const E = await api.estado();
  assert.equal(E.partida.escenario, 'aldea');
  assert.equal(E.partida.premio_sats, 0);
  assert.equal(E.escenario_textos.deterioro, 'se agria');
  assert.deepEqual(E.bienes.map((b) => b.nombre), ['Leche', 'Cuerda', 'Barro', 'Semillas', 'Tinte', 'Resina']);
  const ini = new Set(E.bienes.map((b) => b.inicial));
  assert.ok(E.encargo.bienes.every((x) => ini.has(x.bien)));
  assert.ok(E.inventario.every((x) => ini.has(x.bien)));
  assert.ok(E.ofertas.every((o) => ini.has(o.da.bien) && ini.has(o.pide.bien)));
  assert.ok(E.registro.every((r) => ini.has(r.da.bien)));
  assert.equal(E.inventario.find((x) => x.bien === 'L').tras_medianoche_c, 540);
  const r = await api.aceptar(14); // bruno da 1 Cuerda y pide 1 Barro
  assert.equal(r.numero, 9);
  assert.equal((await api.estado()).inventario.find((x) => x.bien === 'C').cantidad_c, 100);
});

test('v2: encargo de hoy de 12 unidades, eventos pasados y máximo de ofertas', async () => {
  const { api } = nuevo();
  const E = await api.estado();
  assert.equal(E.partida.ofertas_abiertas_max, 3);
  assert.deepEqual(E.eventos, [{ noche: 1, tipo: 'plaga', bien: 'R' }], 'solo los que ya han pasado');
  assert.equal(E.encargo.bienes.reduce((a, r) => a + r.cantidad_c, 0), 1200);
  assert.equal(E.inventario.reduce((a, x) => a + x.cantidad_c, 0), 1800);
});

test('v1.2: las ofertas dirigidas a otro no existen para mí', async () => {
  const { api } = nuevo();
  const E = await api.estado();
  assert.ok(!E.ofertas.some((o) => o.id === 13), 'la #13 de hugo para fede no se ve');
  assert.ok(E.ofertas.every((o) => !o.destinatario || o.mia || o.para_mi));
  assert.deepEqual((await codigo(api.retirar(13))).slice(0, 2), [404, 'oferta_no_existe']);
});

test('v1.3: como mucho 3 ofertas abiertas por jugador', async () => {
  const { api } = nuevo();
  const o = (b) => ({ da: { bien: 'F', cantidad_c: 100 }, pide: { bien: b, cantidad_c: 100 } });
  await api.ofrecer(o('M')); // con la #15 de ejemplo, 2 abiertas
  await api.ofrecer(o('E')); // 3
  const [st, code, msg] = await codigo(api.ofrecer(o('P')));
  assert.deepEqual([st, code], [409, 'demasiadas_ofertas']);
  assert.match(msg, /Retira/);
  await api.retirar(15);
  await api.ofrecer(o('P')); // al retirar una, vuelve a caber
  assert.equal((await api.estado()).ofertas.filter((x) => x.mia).length, 3);
});

test('v2: medianoche con entrega (todo o nada), reposición, eventos y clasificación', async () => {
  const { api, mock } = nuevo();
  // Día 2: el encargo pide 6 Fibra y 6 Regolito; ana tiene 8 Fibra y 4 Regolito: no se entrega nada.
  await mock.medianoche();
  let E = await api.estado();
  const q = (b) => (E.inventario.find((x) => x.bien === b) || { cantidad_c: 0 }).cantidad_c;
  assert.deepEqual(E.mis_dias.dias.map((x) => x.cumplido), [true, false]);
  assert.equal(E.mis_dias.racha, 0);
  assert.equal(q('F'), 800, 'sin entrega no se toca nada');
  assert.equal(q('R'), 600, 'reposición: +2 de algo que no está en el encargo de mañana');
  assert.equal(q('H'), 540, 'el perecedero se deteriora');
  assert.equal(E.encargo.dia, 3);
  assert.deepEqual(E.eventos.map((e) => e.noche), [1], 'la noche 2 no tiene suceso');
  assert.equal(E.clasificacion.tras_dia, 2);
  for (const g of E.clasificacion.grupos) {
    assert.ok(g.dias > 0 && g.jugadores.length > 0, 'solo quien lleva algún día');
    assert.ok(g.jugadores.every((j) => j.racha === null || j.racha >= 2), 'racha solo desde 2');
  }
  assert.deepEqual(E.clasificacion.grupos.map((g) => g.dias), [...E.clasificacion.grupos.map((g) => g.dias)].sort((a, b) => b - a));
  // Día 3: el encargo pide 4 Hielo, 4 Musgo y 4 Esporas. Se le da todo y se entrega: se consume.
  Object.assign(mock._interno.saldos.ana, { H: 500, M: 400, E: 400 });
  await mock.medianoche();
  E = await api.estado();
  assert.deepEqual(E.mis_dias.dias.map((x) => x.cumplido), [true, false, true]);
  assert.equal(q('M'), 0, 'entregado: se consume');
  assert.equal(q('F'), 900, 'cosecha de Fibra: +1 sobre 8');
  assert.equal(q('E'), 200, 'entregado y repuesto: +2 de algo que no está en el encargo de mañana');
  assert.deepEqual(E.eventos.map((e) => [e.noche, e.tipo, e.bien]), [[1, 'plaga', 'R'], [3, 'cosecha', 'F']]);
});

// El mock tiene que tener la misma forma que el API real. tests/volcar_estado_api.py (en la raíz del
// repo) vuelca GET /api/estado de una partida de prueba a estado-api-v2.json, y la prueba de Python
// test_miniapp_contrato_front comprueba que el fichero sigue al día con la vista.
const caminos = (o, pre = '') => {
  if (Array.isArray(o)) return o.length ? o.flatMap((x) => caminos(x, pre + '[]')) : [pre + '[]'];
  if (o && typeof o === 'object') {
    const ks = Object.keys(o);
    return ks.length ? ks.flatMap((k) => [pre + '.' + k, ...caminos(o[k], pre + '.' + k)]) : [pre];
  }
  return [];
};
// Los caminos bajo una lista vacía o un null no se pueden comparar: se ignoran en los dos lados.
const comparable = (cs) => {
  const vacios = cs.filter((c) => c.endsWith('[]') && !cs.some((x) => x.startsWith(c + '.')));
  return new Set(cs.filter((c) => !vacios.some((v) => c.startsWith(v + '.') || c === v)));
};
test('v2: el mock tiene la forma del API real (estado-api-v2.json)', async () => {
  const real = JSON.parse(require('node:fs').readFileSync(require('node:path').join(__dirname, 'estado-api-v2.json'), 'utf8'));
  const { api, mock } = nuevo();
  await api.retirar(15);                 // para que haya mis_ofertas_cerradas y una oferta propia cerrada
  const enJuego = await api.estado();
  for (let i = 0; i < 4; i++) await mock.medianoche();
  const cerrada = await api.estado();
  for (const [nombre, m, r] of [['en_juego', enJuego, real.en_juego], ['cerrada', cerrada, real.cerrada]]) {
    const cm = comparable([...new Set(caminos(m))]);
    const cr = comparable([...new Set(caminos(r))]);
    const soloMock = [...cm].filter((c) => !cr.has(c) && ![...cr].some((x) => c.startsWith(x + '.')));
    const soloReal = [...cr].filter((c) => !cm.has(c) && ![...cm].some((x) => c.startsWith(x + '.')));
    assert.deepEqual([soloMock, soloReal], [[], []], `${nombre}: claves distintas entre el mock y el API`);
  }
});
