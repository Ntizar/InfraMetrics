/* =====================================================================
   AURORA · NÚCLEO v11 — JS mínimo
   Solo lo que el CSS no puede hacer: estados de carga reales, pestañas,
   avisos flotantes y cambio de tema/marca. Sin dependencias. ~3 KB.
   API: nz.cargar(btn, promesa) · nz.progreso(btn, 0..1) · nz.aviso(txt)
        nz.tema('noche'|'dia') · nz.marca('azul'|'naranja'|'blanco'|'negro')
   ===================================================================== */
(function () {
  'use strict';

  var nz = {};

  /* --- 1. Botón: cargando de verdad --------------------------------- */
  /* Uso: nz.cargar(btn, fetch(...))  o  nz.cargar(btn, 1500 para simular) */
  nz.cargar = function (btn, tarea) {
    if (!btn || btn.getAttribute('aria-busy') === 'true') return Promise.resolve();
    btn.setAttribute('aria-busy', 'true');
    btn.removeAttribute('data-progreso');
    var p = typeof tarea === 'number'
      ? new Promise(function (r) { setTimeout(r, tarea); })
      : Promise.resolve(tarea);
    return p.then(function (v) {
      btn.removeAttribute('aria-busy');
      return nz.marcar(btn, 'ok', 900).then(function () { return v; });
    }).catch(function (e) {
      btn.removeAttribute('aria-busy');
      nz.marcar(btn, 'error', 1400);
      throw e;
    });
  };

  /* --- 2. Progreso dentro del botón --------------------------------- */
  nz.progreso = function (btn, parte) {
    if (!btn) return;
    btn.setAttribute('data-progreso', '');
    btn.style.setProperty('--_p', Math.max(0, Math.min(1, parte)) * 100 + '%');
    if (parte >= 1) {
      btn.removeAttribute('data-progreso');
      btn.style.removeProperty('--_p');
      nz.marcar(btn, 'ok', 900);
    }
  };

  /* --- 3. Marca de resultado (ok / error) --------------------------- */
  nz.marcar = function (btn, estado, ms) {
    btn.setAttribute('data-estado', estado);
    return new Promise(function (r) {
      setTimeout(function () {
        btn.removeAttribute('data-estado');
        r();
      }, ms || 900);
    });
  };

  /* --- 4. Pestañas y segmentados ------------------------------------ */
  nz.tabs = function (grupo) {
    grupo.addEventListener('click', function (e) {
      var b = e.target.closest('button[role="tab"],button');
      if (!b || !grupo.contains(b)) return;
      grupo.querySelectorAll('button').forEach(function (o) {
        o.setAttribute('aria-selected', String(o === b));
        o.setAttribute('aria-pressed', String(o === b));
      });
    });
  };

  /* --- 5. Aviso flotante -------------------------------------------- */
  nz.aviso = function (texto, ms) {
    var t = document.createElement('div');
    t.className = 'nz-toast';
    t.setAttribute('role', 'status');
    t.textContent = texto;
    document.body.appendChild(t);
    requestAnimationFrame(function () { t.setAttribute('data-visible', ''); });
    setTimeout(function () {
      t.removeAttribute('data-visible');
      setTimeout(function () { t.remove(); }, 300);
    }, ms || 2600);
  };

  /* --- 5b. Hoja de opciones ----------------------------------------- */
  /* Uso: nz.hoja('mas') abre <dialog id="mas" class="nz-hoja">. */
  nz.hoja = function (id) {
    var d = typeof id === 'string' ? document.getElementById(id) : id;
    if (!d) return;
    if (d.open) { d.close(); return; }
    if (typeof d.showModal === 'function') d.showModal(); else d.setAttribute('open', '');
    /* cerrar al tocar fuera */
    d.addEventListener('click', function (e) {
      var r = d.getBoundingClientRect();
      var dentro = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
      if (!dentro) d.close();
    }, { once: true });
  };
  nz.cerrarHoja = function (id) {
    var d = typeof id === 'string' ? document.getElementById(id) : id;
    if (d && d.open) d.close();
  };

  /* --- 6. Tema y marca ---------------------------------------------- */
  nz.tema = function (t) {
    document.documentElement.setAttribute('data-nz-tema', t);
    try { localStorage.setItem('nz-tema', t); } catch (e) {}
  };
  nz.marca = function (m) {
    document.documentElement.setAttribute('data-nz-marca', m);
    try { localStorage.setItem('nz-marca', m); } catch (e) {}
  };

  /* --- 7. Listo: engancha lo declarativo ---------------------------- */
  document.addEventListener('DOMContentLoaded', function () {
    try {
      var t = localStorage.getItem('nz-tema');
      var m = localStorage.getItem('nz-marca');
      if (t) document.documentElement.setAttribute('data-nz-tema', t);
      if (m) document.documentElement.setAttribute('data-nz-marca', m);
    } catch (e) {}

    /* [data-carga="1200"] en un botón: al pulsarlo se pone a cargar */
    document.addEventListener('click', function (e) {
      var b = e.target.closest('[data-carga]');
      if (!b) return;
      e.preventDefault();
      nz.cargar(b, parseInt(b.getAttribute('data-carga'), 10) || 1500);
    });

    document.querySelectorAll('[data-tabs]').forEach(nz.tabs);

    /* [data-hoja="mas"] abre la hoja indicada */
    document.addEventListener('click', function (e) {
      var b = e.target.closest('[data-hoja]');
      if (!b) return;
      e.preventDefault();
      nz.hoja(b.getAttribute('data-hoja'));
    });
  });

  window.nz = nz;
})();
