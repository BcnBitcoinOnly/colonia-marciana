/* Cliente del API de la Mini App (contrato v2.0; el transporte no cambia desde v1). Sin lógica de juego: solo transporte.
   Con `mock` habla con el servidor de mentira de mock.js en lugar de con la red. */
(function (root) {
  'use strict';

  class ApiError extends Error {
    constructor(status, code, mensaje) {
      super(mensaje);
      this.status = status; // 0 = sin conexión
      this.code = code;
      this.mensaje = mensaje;
    }
  }

  function uuid() {
    if (root.crypto && root.crypto.randomUUID) return root.crypto.randomUUID();
    const b = root.crypto.getRandomValues(new Uint8Array(16));
    b[6] = (b[6] & 0x0f) | 0x40;
    b[8] = (b[8] & 0x3f) | 0x80;
    const h = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
    return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
  }

  function crearCliente(cfg) {
    const base = (cfg.base || '/api').replace(/\/+$/, '');
    const mock = cfg.mock || null;

    async function llamar(method, ruta, body, clave) {
      const headers = { Accept: 'application/json' };
      if (cfg.initData) headers['X-Telegram-Init-Data'] = cfg.initData;
      if (body) headers['Content-Type'] = 'application/json';
      if (clave) headers['Idempotency-Key'] = clave;

      let status;
      let json = null;
      if (mock) {
        await new Promise((r) => setTimeout(r, cfg.latencia == null ? 120 + Math.random() * 260 : cfg.latencia));
        const r = await mock.handle(method, '/api' + ruta, body ? JSON.parse(JSON.stringify(body)) : null, headers);
        status = r.status;
        json = r.body;
      } else {
        let res;
        try {
          res = await fetch(base + ruta, {
            method, headers, body: body ? JSON.stringify(body) : undefined, cache: 'no-store',
          });
        } catch (e) {
          throw new ApiError(0, 'sin_conexion', 'No hay conexión con el servidor. Vuelve a intentarlo en unos segundos.');
        }
        status = res.status;
        try { json = await res.json(); } catch (e) { json = null; }
      }
      if (status >= 200 && status < 300) return json;
      throw new ApiError(status, (json && json.error) || 'error_desconocido',
        (json && json.mensaje) || `El servidor ha respondido con un error (${status}).`);
    }

    return {
      estado: (desde) => llamar('GET', '/estado' + (desde != null ? `?registro_desde=${encodeURIComponent(desde)}` : '')),
      ofrecer: (body, clave) => llamar('POST', '/ofertas', body, clave),
      aceptar: (id, clave) => llamar('POST', `/ofertas/${encodeURIComponent(id)}/aceptar`, null, clave),
      retirar: (id, clave) => llamar('DELETE', `/ofertas/${encodeURIComponent(id)}`, null, clave),
      dar: (body, clave) => llamar('POST', '/dar', body, clave),
    };
  }

  /* Una clave de idempotencia por acción del usuario. Se conserva solo si la petición
     no llegó a tener respuesta (sin conexión), para que reintentar no duplique nada. */
  function accion() {
    let clave = null;
    return async (fn) => {
      clave = clave || uuid();
      try {
        const r = await fn(clave);
        clave = null;
        return r;
      } catch (e) {
        if (!(e instanceof ApiError) || e.status !== 0) clave = null;
        throw e;
      }
    };
  }

  root.AppApi = { crearCliente, accion, ApiError, uuid };
})(typeof window !== 'undefined' ? window : globalThis);
