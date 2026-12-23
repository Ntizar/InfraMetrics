'use strict';
/* InfraMetrics — visor.
   Carga visor.json (observaciones compactas) y calcula búsqueda, estadística y gráficos
   en el navegador. Sin dependencias externas. */

/* ------------------------------ utilidades ------------------------------ */
const $ = (s, r = document) => r.querySelector(s);
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const norm = (s) => String(s == null ? '' : s).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
const _grp = (ip) => ip.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
const fmtInt = (v) => { if (v == null || Number.isNaN(v)) return '—'; const n = Math.round(v); return (n < 0 ? '-' : '') + _grp(String(Math.abs(n))); };
const fmtN = (v) => {
  if (v == null || Number.isNaN(v)) return '—';
  const a = Math.abs(v);
  const d = a >= 1000 ? 0 : (a >= 10 ? 2 : 3);
  const [ip, fp] = a.toFixed(d).split('.');
  const dec = fp ? fp.replace(/0+$/, '') : '';
  return (v < 0 ? '-' : '') + _grp(ip) + (dec ? ',' + dec : '');
};
const fmtMoney = (v) => v == null ? '—' : fmtN(v) + ' €';
const fmtPct = (v) => v == null ? '—' : (v * 100).toLocaleString('es-ES', { maximumFractionDigits: 1 }) + ' %';
function fmtShort(v) {
  if (v == null) return '—';
  const a = Math.abs(v);
  if (a >= 1e6) return (v / 1e6).toLocaleString('es-ES', { maximumFractionDigits: 2 }) + ' M';
  if (a >= 1e4) return (v / 1e3).toLocaleString('es-ES', { maximumFractionDigits: 0 }) + ' k';
  if (a >= 10) return v.toLocaleString('es-ES', { maximumFractionDigits: 1 });
  return v.toLocaleString('es-ES', { maximumFractionDigits: 3 });
}

/* ------------------------------ estado ------------------------------ */
let D = null;
let ITEMS = [];        // {i, code, name, famIdx, fam, unit, nn, nc, nf}
let OBS = [];          // OBS[itemIdx] = [[price, provIdx, yearIdx, catIdx, contractIdx, docIdx], ...]
let CONTRACTS = [];    // {i, id, title, provIdx, yearIdx, budget, award, date, status, url, nObs}
let DOCS = [];         // [title, url, format] — documento original de la observación
let OBSV = { idx: -1, sort: 'price', dir: 'desc', limit: 100 };
let ITEM_NE = [];      // nº de observaciones de categoría E por concepto
let COMP = null;       // composición típica (BC3 ~D) por concepto: {idx: [nModal, nDocs, [[desc,ud,precio,factor,rend,tipo]...]]}
let PERS = null;       // precio de hora de personal (personal.json)
let _persPid = null;
function cargarPersonal() {
  if (_persPid) return _persPid;
  const v = encodeURIComponent(D.generado || '1');
  _persPid = fetch('personal.json?v=' + v).then((r) => r.ok ? r.json() : null).then((j) => {
    PERS = j || { roles: [], titulos: [], gremios: [] };
    const h = parseHash();
    if ((h.parts[0] || '') === 'personal') render();
  }).catch(() => { PERS = { roles: [], titulos: [], gremios: [] }; });
  return _persPid;
}
let _compPid = null;
function cargarComposiciones() {
  if (_compPid) return _compPid;
  const v = encodeURIComponent((D.generado || '').slice(0, 13));
  _compPid = fetch('composiciones.json?v=' + v).then((r) => r.ok ? r.json() : {}).then((j) => {
    COMP = j || {};
    const h = parseHash();
    if ((h.parts[0] || '') === 'stats') render();
  }).catch(() => { COMP = {}; });
  return _compPid;
}
let BU = { y: '', p: '' };   // filtro del presupuesto (año / provincia)
let YEARS = [];        // números
let CATS = ['E', 'D'];
let AGG = null;        // agregados generales
let SQ = null;         // estado de la búsqueda
let CS = null;         // estado de comparar
let AG = null;         // estado de agrupar

const DEFAULT_Q = { y0: 2000, y1: 2026, prov: -1, cat: 'E' };

/* ------------------------------ estadística ------------------------------ */
function quantile(s, p) {
  const pos = (s.length - 1) * p;
  const lo = Math.floor(pos), hi = Math.ceil(pos);
  return s[lo] + (s[hi] - s[lo]) * (pos - lo);
}
function statsOf(vals, contracts) {
  const n = vals.length;
  if (!n) return null;
  const s = vals.slice().sort((a, b) => a - b);
  let sum = 0;
  for (let i = 0; i < n; i++) sum += s[i];
  const mean = sum / n;
  let ss = 0;
  for (let i = 0; i < n; i++) { const d = s[i] - mean; ss += d * d; }
  const std = n > 1 ? Math.sqrt(ss / (n - 1)) : 0;
  const p10 = quantile(s, .1), p25 = quantile(s, .25), median = quantile(s, .5),
        p75 = quantile(s, .75), p90 = quantile(s, .9);
  return {
    n, contracts: contracts == null ? null : contracts,
    min: s[0], max: s[n - 1], p10, p25, median, p75, p90, mean, std,
    iqr: p75 - p25, cv: mean ? std / Math.abs(mean) : null,
  };
}

const _stCache = new Map();
function itemStats(i, cat) {
  const key = i + '|' + cat;
  if (_stCache.has(key)) return _stCache.get(key);
  const arr = OBS[i];
  if (!arr || !arr.length) { _stCache.set(key, null); return null; }
  const vals = []; const cs = new Set();
  for (const o of arr) {
    if (cat && cat !== 'all' && CATS[o[3]] !== cat) continue;
    vals.push(o[0]); cs.add(o[4]);
  }
  const st = vals.length ? statsOf(vals, cs.size) : null;
  _stCache.set(key, st);
  return st;
}

/* filtros {y0, y1, prov, cat} sobre arrays [price, provIdx, yearIdx, catIdx, contractIdx] */
function fDeQ(q) {
  return {
    y0: q.y0 !== undefined && q.y0 !== '' ? +q.y0 : DEFAULT_Q.y0,
    y1: q.y1 !== undefined && q.y1 !== '' ? +q.y1 : DEFAULT_Q.y1,
    prov: q.prov !== undefined && q.prov !== '' ? +q.prov : DEFAULT_Q.prov,
    cat: q.cat || DEFAULT_Q.cat,
  };
}
function filterObs(arr, f) {
  const cat = f.cat;
  return arr.filter((o) => {
    if (cat !== 'all' && CATS[o[3]] !== cat) return false;
    if (f.prov >= 0 && o[1] !== f.prov) return false;
    const y = YEARS[o[2]];
    return y >= f.y0 && y <= f.y1;
  });
}

/* ------------------------------ preparación ------------------------------ */
function prep() {
  YEARS = (D.anios || []).map((y) => +y);
  CATS = D.cats || ['E', 'D'];
  ITEMS = D.items.map((x, i) => {
    const code = x[0] || '', name = x[1] || '', fam = D.familias[x[2]] || '', unit = D.unidades[x[3]] || '';
    const desc = x[5] || '', ndesc = x[6] || 0;
    return { i, code, name, famIdx: x[2], fam, unit, spec: !!x[4], desc, ndesc,
             nn: norm(name), nc: norm(code), nf: norm(fam), nd: norm(desc) };
  });
  OBS = Array.from({ length: ITEMS.length }, () => []);
  ITEM_NE = new Array(ITEMS.length).fill(0);
  const catE = CATS.indexOf('E');
  for (const o of D.obs) {
    OBS[o[0]].push([o[1], o[2], o[3], o[4], o[5], o[6]]);
    if (o[4] === catE) ITEM_NE[o[0]]++;
  }
  DOCS = D.documentos || [];
  COMP = null;            // se carga bajo demanda: composiciones.json (solo al abrir fichas)
  cargarComposiciones();
  PERS = null;            // ídem: personal.json (precio de hora de personal)
  cargarPersonal();

  const nObsC = new Array(D.contratos.length).fill(0);
  for (const o of D.obs) nObsC[o[5]]++;
  CONTRACTS = D.contratos.map((c, i) => ({
    i, id: c[0], title: c[1], provIdx: c[2], yearIdx: c[3], year: YEARS[c[3]],
    budget: c[4], award: c[5], date: c[6] || '', status: c[7] || '', url: c[8] || '', nObs: nObsC[i],
  }));

  // agregados generales
  const byYear = new Map(), byFam = new Map(), byProv = new Map(), byUnit = new Map();
  for (const o of D.obs) {
    const it = ITEMS[o[0]];
    const y = YEARS[o[3]];
    byYear.set(y, (byYear.get(y) || 0) + 1);
    byFam.set(it.fam, (byFam.get(it.fam) || 0) + 1);
    byProv.set(o[2], (byProv.get(o[2]) || 0) + 1);
    byUnit.set(it.unit, (byUnit.get(it.unit) || 0) + 1);
  }
  // familias con mediana (E)
  const famStats = new Map();
  for (const it of ITEMS) {
    let g = famStats.get(it.fam);
    if (!g) { g = { nItems: 0, vals: [], cs: new Set() }; famStats.set(it.fam, g); }
    g.nItems++;
    for (const o of OBS[it.i]) {
      if (CATS[o[3]] !== 'E') continue;
      g.vals.push(o[0]); g.cs.add(o[4]);
    }
  }
  AGG = {
    byYear: [...byYear.entries()].map(([k, v]) => ({ k, v })).sort((a, b) => a.k - b.k),
    byFam: [...byFam.entries()].map(([k, v]) => ({ k, v })).sort((a, b) => b.v - a.v),
    byProv: [...byProv.entries()].map(([k, v]) => ({ k, v })).sort((a, b) => b.v - a.v),
    byUnit: [...byUnit.entries()].map(([k, v]) => ({ k, v })).sort((a, b) => b.v - a.v),
    famStats: new Map([...famStats.entries()].map(([k, g]) => [k, {
      nItems: g.nItems, nObs: g.vals.length,
      st: g.vals.length ? statsOf(g.vals, g.cs.size) : null,
    }])),
  };
}

/* ------------------------------ gráficos ------------------------------ */
function hbarsHTML(data, opt = {}) {
  if (!data.length) return '<div class="empty">Sin datos</div>';
  const mx = Math.max(...data.map((d) => d.v), 1e-9);
  return '<div class="hbars">' + data.map((d) => {
    const w = Math.max(0.6, 100 * d.v / mx);
    return `<div class="hb" title="${esc(d.t || d.l + ': ' + fmtN(d.v))}">
      <span class="hb-l">${esc(d.l)}</span>
      <span class="hb-t"><i style="width:${w.toFixed(1)}%;${d.c ? 'background:' + d.c : ''}"></i></span>
      <span class="hb-v">${esc(d.f ? d.f(d.v) : fmtN(d.v))}</span></div>`;
  }).join('') + '</div>';
}

function vbarsHTML(data, opt = {}) {
  if (!data.length) return '<div class="empty">Sin datos</div>';
  const mx = Math.max(...data.map((d) => d.v), 1e-9);
  return '<div class="vbars" style="height:' + (opt.h || 185) + 'px">' + data.map((d) => {
    const h = Math.max(0.8, 100 * d.v / mx);
    return `<div class="vb${d.lt ? ' lt' : ''}" title="${esc(d.t || d.l + ': ' + fmtN(d.v))}">
      ${opt.labels ? `<span class="t">${esc(d.f ? d.f(d.v) : fmtShort(d.v))}</span>` : ''}
      <i style="height:${h.toFixed(1)}%"></i>
      <span class="l">${esc(d.l)}</span></div>`;
  }).join('') + '</div>';
}

function boxSVG(st, opt = {}) {
  if (!st) return '<div class="empty">Sin observaciones con estos filtros</div>';
  const W = 760, H = 138, L = 26, R = 26, TOP = 32, BH = 42, BASE = TOP + BH;
  const lo = opt.dmin != null ? opt.dmin : st.min;
  const hi = opt.dmax != null ? opt.dmax : st.max;
  const useLog = opt.log !== false && (hi / Math.max(lo, 1e-6)) > 40;
  const f = useLog ? (v) => Math.log10(Math.max(v, 1e-6)) : (v) => v;
  const a = f(Math.max(lo, 1e-6)), b = f(Math.max(hi, 1e-6));
  const span = (b - a) || 1;
  const X = (v) => L + (W - L - R) * (f(Math.max(v, lo)) - a) / span;
  const y = TOP + BH / 2;
  const xmin = X(st.min), xmax = X(st.max), x25 = X(st.p25), x50 = X(st.median), x75 = X(st.p75);
  const x10 = X(st.p10), x90 = X(st.p90);
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="boxplot">
    <line x1="${xmin}" y1="${y}" x2="${xmax}" y2="${y}" stroke="var(--line2)" stroke-width="2"/>
    <line x1="${xmin}" y1="${y - 8}" x2="${xmin}" y2="${y + 8}" stroke="var(--line2)" stroke-width="2"/>
    <line x1="${xmax}" y1="${y - 8}" x2="${xmax}" y2="${y + 8}" stroke="var(--line2)" stroke-width="2"/>
    <line x1="${x10}" y1="${y - 5}" x2="${x10}" y2="${y + 5}" stroke="var(--dim)" stroke-width="1"/>
    <line x1="${x90}" y1="${y - 5}" x2="${x90}" y2="${y + 5}" stroke="var(--dim)" stroke-width="1"/>
    <rect x="${x25}" y="${TOP}" width="${Math.max(2, x75 - x25)}" height="${BH}" fill="var(--acc)" fill-opacity=".18" stroke="var(--acc)" stroke-width="1.5" rx="3"/>
    <line x1="${x50}" y1="${TOP}" x2="${x50}" y2="${BASE}" stroke="var(--acc)" stroke-width="3"/>
    <text x="${x50}" y="${TOP - 8}" fill="var(--acc)" font-size="12" font-weight="700" text-anchor="middle" font-family="var(--mono)">${esc(fmtN(st.median))}</text>
    <text x="${Math.min(xmin, W - L)}" y="${BASE + 18}" fill="var(--dim)" font-size="11" text-anchor="start" font-family="var(--mono)">${esc(fmtN(st.min))}</text>
    <text x="${Math.max(xmax, L)}" y="${BASE + 18}" fill="var(--dim)" font-size="11" text-anchor="end" font-family="var(--mono)">${esc(fmtN(st.max))}</text>`;
  if (Math.abs(x75 - x25) > 64) {
    s += `<text x="${x25}" y="${BASE + 18}" fill="var(--dim)" font-size="10.5" text-anchor="middle" font-family="var(--mono)">${esc(fmtShort(st.p25))}</text>
          <text x="${x75}" y="${BASE + 18}" fill="var(--dim)" font-size="10.5" text-anchor="middle" font-family="var(--mono)">${esc(fmtShort(st.p75))}</text>`;
  }
  s += `<text x="${L}" y="${H - 6}" fill="var(--dim2)" font-size="10">min · P10 · P25 · mediana · P75 · P90 · max${useLog ? '  (escala log)' : ''}</text></svg>`;
  return s;
}

function histSVG(vals, opt = {}) {
  if (!vals || vals.length < 2) return '<div class="empty">Hacen falta al menos 2 observaciones</div>';
  const W = 760, H = 172, L = 32, R = 12, T = 8, B = 26;
  let mn = Infinity, mx = -Infinity;
  for (const v of vals) { if (v < mn) mn = v; if (v > mx) mx = v; }
  const lo = Math.log10(Math.max(mn, 1e-4)), hi = Math.log10(Math.max(mx, 1e-4));
  const nb = 24;
  const span = (hi - lo) || 1;
  const bins = new Array(nb).fill(0);
  for (const v of vals) {
    const k = Math.min(nb - 1, Math.floor((Math.log10(Math.max(v, 1e-4)) - lo) / span * nb));
    bins[k]++;
  }
  const bmax = Math.max(...bins) || 1;
  const bw = (W - L - R) / nb;
  let s = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="histograma">`;
  let acc = 0;
  for (let i = 0; i < nb; i++) {
    const v = bins[i];
    if (!v) continue;
    const h = (H - T - B) * v / bmax;
    const x = L + i * bw;
    const y = H - B - h;
    const e0 = Math.pow(10, lo + span * i / nb), e1 = Math.pow(10, lo + span * (i + 1) / nb);
    s += `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${Math.max(1, bw - 1).toFixed(1)}" height="${h.toFixed(1)}" fill="var(--blue)" fill-opacity=".8" rx="1"><title>${esc(fmtShort(e0))} – ${esc(fmtShort(e1))}: ${v} obs</title></rect>`;
    acc += v;
  }
  for (let i = 0; i <= 4; i++) {
    const p = lo + span * i / 4;
    const x = L + (W - L - R) * i / 4;
    s += `<text x="${x.toFixed(1)}" y="${H - 8}" fill="var(--dim)" font-size="10.5" text-anchor="${i === 0 ? 'start' : (i === 4 ? 'end' : 'middle')}" font-family="var(--mono)">${esc(fmtShort(Math.pow(10, p)))}</text>`;
    s += `<line x1="${x.toFixed(1)}" y1="${H - B}" x2="${x.toFixed(1)}" y2="${H - B + 4}" stroke="var(--line2)"/>`;
  }
  s += `<text x="${L}" y="${T + 8}" fill="var(--dim)" font-size="10.5">frecuencia (bins log)</text></svg>`;
  return s;
}

/* ------------------------------ filtros UI ------------------------------ */
function filtrosHTML(q, opt = {}) {
  const f = fDeQ(q);
  const y0 = YEARS.map((y) => `<option value="${y}" ${y === f.y0 ? 'selected' : ''}>${y}</option>`).join('');
  const y1 = YEARS.map((y) => `<option value="${y}" ${y === f.y1 ? 'selected' : ''}>${y}</option>`).join('');
  const prov = '<option value="-1">Todas</option>' + D.provincias.map((p, i) => i === 0 ? '' :
    `<option value="${i}" ${i === f.prov ? 'selected' : ''}>${esc(p[1])}</option>`).join('');
  const cats = `<option value="all" ${f.cat === 'all' ? 'selected' : ''}>Todas (E+D)</option>
    <option value="E" ${f.cat === 'E' ? 'selected' : ''}>E · precio de proyecto</option>
    <option value="D" ${f.cat === 'D' ? 'selected' : ''}>D · estimado por baja</option>`;
  return `<div class="filters">
    <label class="fld">Año desde<select data-qk="y0">${y0}</select></label>
    <label class="fld">Año hasta<select data-qk="y1">${y1}</select></label>
    <label class="fld">Provincia<select data-qk="prov">${prov}</select></label>
    <label class="fld">Evidencia<select data-qk="cat">${cats}</select></label>
  </div>`;
}

/* ------------------------------ router ------------------------------ */
const NAV = [
  ['inicio', 'Inicio', '⌂'],
  ['resumen', 'Resumen', '▤'],
  ['buscar', 'Buscar', '⌕'],
  ['stats', 'Estadísticas', '▥'],
  ['comparar', 'Comparar', '⇄'],
  ['personal', 'Personal', '⚒'],
  ['agrupar', 'Agrupar', '⊞'],
  ['presupuesto', 'Presupuesto', '€'],
  ['explorar', 'Explorar', '◎'],
  ['proyectos', 'Proyectos', '▦'],
  ['metodologia', 'Metodología', '§'],
];
const TITLES = {
  inicio: 'InfraMetrics · precios reales de obra',
  resumen: 'Resumen', buscar: 'Buscar un precio', stats: 'Estadísticas del concepto',
  comparar: 'Comparar conceptos', agrupar: 'Constructor de estadísticas', presupuesto: 'Presupuesto',
  personal: 'Precio de la hora de personal',
  explorar: 'Explorar el catálogo', proyectos: 'Expedientes con precios', metodologia: 'Metodología',
};

function parseHash() {
  const h = location.hash || '';
  let raw = h.startsWith('#/') ? h.slice(2) : h.replace(/^#/, '');
  const qi = raw.indexOf('?');
  const path = qi >= 0 ? raw.slice(0, qi) : raw;
  const qs = qi >= 0 ? raw.slice(qi + 1) : '';
  const q = {};
  new URLSearchParams(qs).forEach((v, k) => { q[k] = v; });
  return { parts: path.split('/').filter(Boolean), q, raw };
}
function buildHash(path, q) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(q || {})) {
    if (v === undefined || v === null || v === '') continue;
    p.set(k, v);
  }
  const s = p.toString();
  return '#/' + path + (s ? '?' + s : '');
}
function go(path, q) { location.hash = buildHash(path, q); }

function renderNav(sec) {
  const nCesta = cestaCodigos().length;
  $('#nav').innerHTML = NAV.map(([k, label, ic]) => `<a href="#/${k}" class="${k === sec ? 'on' : ''}"><span class="ic">${ic}</span>${label}${k === 'presupuesto' && nCesta ? ` <span class="tag" style="margin-left:auto">${nCesta}</span>` : ''}</a>`).join('');
  $('#title').textContent = TITLES[sec] || 'InfraMetrics';
  $('#foot').innerHTML = `snapshot <b>${esc((D.generado || '').slice(0, 10))}</b><br>${fmtInt(D.resumen.obs_total)} obs · ${fmtInt(D.resumen.items)} conceptos<br>PLACSP · datos públicos`;
}

function render() {
  const { parts, q } = parseHash();
  const sec = parts[0] || 'inicio';
  renderNav(sec);
  const view = $('#view');
  let html = '';
  try {
    if (sec === 'inicio') html = viewInicio(q, parts);
    else if (sec === 'resumen') html = viewResumen(q, parts);
    else if (sec === 'buscar') html = viewBuscar(q, parts);
    else if (sec === 'stats') html = viewStats(q, parts);
    else if (sec === 'presupuesto') html = viewPresupuesto(q, parts);
    else if (sec === 'personal') html = viewPersonal(q, parts);
    else if (sec === 'comparar') html = viewComparar(q, parts);
    else if (sec === 'agrupar') html = viewAgrupar(q, parts);
    else if (sec === 'explorar') html = viewExplorar(q, parts);
    else if (sec === 'proyectos') html = viewProyectos(q, parts);
    else if (sec === 'metodologia') html = viewMetodologia(q, parts);
    else html = '<div class="card">Sección no encontrada.</div>';
  } catch (err) {
    console.error(err);
    html = '<div class="err">Error al pintar: ' + esc(err.message) + '</div>';
  }
  view.innerHTML = html;
  view.onclick = null;   // cada vista cablea su propio onclick si lo necesita

  // delegación global de cambios de filtro
  view.onchange = (e) => {
    const el = e.target;
    if (el.dataset && el.dataset.qk) {
      const cur = parseHash();
      const nq = Object.assign({}, cur.q);
      nq[el.dataset.qk] = el.value;
      if (el.dataset.qk === 'y0' || el.dataset.qk === 'y1' || el.dataset.qk === 'prov') nq[el.dataset.qk] = el.value;
      go(cur.parts.join('/'), nq);
    } else if (sec === 'buscar' && el.id && el.id.startsWith('f-')) {
      SQ[el.id.slice(2)] = el.value;
      SQ.limit = 100;
      syncSearchURL();
      renderSearchResults();
    } else if (sec === 'agrupar' && el.id && el.id.startsWith('a-')) {
      const cur = parseHash();
      go('agrupar', Object.assign({}, cur.q, { dim: AG.dim, met: AG.met, [el.id.slice(2)]: el.value }));
    } else if (sec === 'proyectos' && el.id === 'p-flt') {
      PJ.q = el.value; renderProyectosTable();
    } else if (sec === 'presupuesto' && el.id === 'buy') {
      BU.y = el.value; render();
    } else if (sec === 'presupuesto' && el.id === 'bup') {
      BU.p = el.value; render();

    }
  };
  try {
    if (sec === 'inicio') wireInicio();
    else if (sec === 'buscar') wireBuscar();
    else if (sec === 'stats') wireStats(parts[1]);
    else if (sec === 'presupuesto') wirePresupuesto();
    else if (sec === 'comparar') wireComparar(q);
    else if (sec === 'agrupar') wireAgrupar(q);
    else if (sec === 'proyectos') wireProyectos();
    else if (sec === 'comparar' || sec === 'agrupar') { /* wiring hecho arriba */ }
  } catch (err) { console.error(err); }

  if (sec === 'buscar' && typeof renderSearchResults === 'function' && $('#search-res')) renderSearchResults();
}

/* ------------------------------ INICIO (landing) ------------------------------ */
const EJEMPLOS = ['hormigon ha 25', 'excavacion', 'tuberia acero', 'luminaria', 'pintura', 'zanja'];

function sugItems(q) {
  const toks = norm(q).split(/\s+/).filter(Boolean);
  if (!toks.length) return [];
  const out = [];
  for (const it of ITEMS) {
    let sc = 0, ok = true;
    for (const t of toks) {
      let ts = 0;
      if (it.nn === t) ts = 160;
      else if (it.nn.startsWith(t)) ts = 95;
      else if (it.nn.includes(t)) ts = 45;
      if (it.nc.includes(t)) ts = Math.max(ts, 30);
      if (it.nf.includes(t)) ts = Math.max(ts, 12);
      if (!ts) { ok = false; break; }
      sc += ts;
    }
    if (ok) out.push([sc, it]);
  }
  out.sort((a, b) => (b[0] - a[0]) || (ITEM_NE[b[1].i] - ITEM_NE[a[1].i]));
  return out.slice(0, 8).map((x) => x[1]);
}

function viewInicio() {
  const R = D.resumen;
  const fams = D.familias.slice().sort((a, b) => a.localeCompare(b, 'es'));
  const chips = EJEMPLOS.map((e) => `<a class="chip" href="${buildHash('buscar', { q: e })}">${esc(e)}</a>`).join('');
  const famChips = fams.map((f) => `<a class="chip" href="${buildHash('buscar', { fam: f })}">${esc(f)}</a>`).join('');
  const bajaPill = R.baja ? `<span class="pill">baja mediana de adjudicación <b>${fmtN((1 - R.baja.med) * 100)} %</b></span>` : '';
  return `<div class="land">
  <section class="land-top">
    <div class="kick">Datos públicos · licitaciones PLACSP · presupuestos BC3</div>
    <h1>Cuánto cuesta de verdad<br>la obra en España</h1>
    <p class="sub">Busca un concepto y mira lo que se presupuesta: precio mediano, rango habitual, cuántas veces aparece y el documento original. Sin registro y sin instalar nada.</p>
    <form class="land-search" id="land-form" autocomplete="off">
      <div class="box"><span class="mg">⌕</span>
        <input id="land-q" placeholder="¿Qué necesitas presupuestar? Ej.: hormigón HA-25, excavación, tubería de acero…" autofocus spellcheck="false">
        <div class="sug" id="land-sug" style="display:none"></div>
      </div>
      <button class="go" type="submit">Buscar</button>
    </form>
    <div class="chips">Prueba con: ${chips}<a class="chip" href="#/personal">€/h oficial 1ª ⚒</a></div>
  </section>
  <div class="land-strip">
    <span class="pill"><b>${fmtInt(R.contratos)}</b> expedientes de obra</span>
    <span class="pill"><b>${fmtInt(R.obs_total)}</b> precios</span>
    <span class="pill"><b>${fmtInt(R.items)}</b> conceptos</span>
    <span class="pill"><b>${fams.length}</b> familias</span>
    ${bajaPill}
  </div>
  <div class="entries">
    <a class="entry" href="#/buscar"><div class="ic">⌕</div><div class="t">Buscar un precio</div>
      <div class="d">Hormigón, excavación, tubería, luminaria… con mediana y rango habitual.</div><div class="m">${fmtInt(R.items)} conceptos</div></a>
    <a class="entry" href="#/presupuesto"><div class="ic">€</div><div class="t">Hacer un presupuesto</div>
      <div class="d">Añade partidas y mira el importe: mediana y lo que queda tras la baja de adjudicación.</div><div class="m">venta estimada</div></a>
    <a class="entry" href="#/personal"><div class="ic">⚒</div><div class="t">Precio de la hora</div>
      <div class="d">De peón a ingeniero, por gremio, con la cuota empresa de la Seguridad Social.</div><div class="m">escalafón completo</div></a>
    <a class="entry" href="#/explorar"><div class="ic">◎</div><div class="t">Explorar y comparar</div>
      <div class="d">Estadísticas por provincia, año, familia y unidad; comparador de conceptos.</div><div class="m">catálogo completo</div></a>
  </div>
  <div class="sec">
    <div class="h"><h3>Explora por familia</h3><span class="s">${fams.length} familias · orden alfabético</span></div>
    <div class="chips">${famChips}</div>
  </div>
  <div class="grid3" style="margin-top:18px">
    <div class="card"><h3>1 · De dónde salen los datos</h3><p class="small muted">De los presupuestos y cuadros de precios BC3 de licitaciones públicas de PLACSP. Cada precio guarda su documento, su URL y su método de extracción.</p></div>
    <div class="card"><h3>2 · Qué te enseñamos</h3><p class="small muted">La mediana del precio de proyecto, el rango habitual (P25–P75), cuántos precios hay y en cuántos expedientes; también la baja real de adjudicación.</p></div>
    <div class="card"><h3>3 · Cómo usarlo</h3><p class="small muted">Busca por lo que necesitas, abre la ficha para ver distribución, evolución y territorio, y súmalo a un presupuesto para comparar con la competencia.</p></div>
  </div>
  <p class="note" style="margin-top:12px">Datos abiertos y reproducibles · <a href="#/metodologia">metodología</a> · <a href="#/proyectos">expedientes</a> · <a href="#/resumen">panel de datos</a></p>
</div>`;
}

function wireInicio() {
  const form = $('#land-form'), inp = $('#land-q'), sug = $('#land-sug');
  if (!form || !inp || !sug) return;
  const showSug = () => {
    const q = inp.value.trim();
    if (q.length < 2) { sug.innerHTML = ''; sug.style.display = 'none'; return; }
    const list = sugItems(q);
    if (!list.length) { sug.style.display = 'none'; return; }
    sug.innerHTML = list.map((it) => {
      const st = itemStats(it.i, 'E');
      return `<div data-i="${it.i}"><span>${esc(it.name)}</span><span class="c">${st ? fmtN(st.median) + ' €/' + esc(it.unit || 'ud') + ' · ' : ''}${esc(it.code)}</span></div>`;
    }).join('');
    sug.style.display = 'block';
  };
  inp.oninput = showSug;
  inp.onkeydown = (e) => { if (e.key === 'Escape') sug.style.display = 'none'; };
  form.onsubmit = (e) => {
    e.preventDefault();
    const v = inp.value.trim();
    if (v) go('buscar', { q: v }); else inp.focus();
  };
  sug.onclick = (e) => {
    const d = e.target.closest('div[data-i]');
    if (d) location.hash = '#/stats/' + d.dataset.i;
  };
}

/* ------------------------------ RESÚMEN ------------------------------ */
function viewResumen() {
  const R = D.resumen;
  let n3 = 0;
  for (const it of ITEMS) { const s = itemStats(it.i, 'E'); if (s && s.n >= 3) n3++; }
  const byYear = AGG.byYear.filter((x) => x.k >= 2000 && x.k <= 2026).map((x) => ({ l: String(x.k), v: x.v }));
  const fams = [...AGG.byFam].sort((a, b) => String(a.k).localeCompare(String(b.k), 'es'))
    .map((x) => ({ l: x.k, v: x.v, f: fmtInt }));
  const provs = AGG.byProv.slice(0, 10).map((x) => ({ l: D.provincias[x.k][1], v: x.v, f: fmtInt }));
  const k = (kk, vv, ss, cls) => `<div class="kpi ${cls || ''}"><div class="k">${kk}</div><div class="v">${vv}</div><div class="s">${ss || ''}</div></div>`;
  return `
  <section class="hero">
    <h2>Precios reales de obra, extraídos de licitación pública</h2>
    <p class="lead">${fmtInt(R.obs_total)} observaciones de precio unitario de ${fmtInt(R.contratos)} expedientes
      (${fmtInt(R.adjudicados)} adjudicados) publicados en PLACSP. Cada observación apunta a la partida original de un
      presupuesto (BC3) y al documento que la acredita. Busca conceptos, filtra por año y provincia, y construye la
      estadística que necesites: todo se calcula aquí, sin API.</p>
  </section>
  <div class="kpis">
    ${k('Expedientes', fmtInt(R.contratos), 'PLACSP · ' + fmtInt(R.adjudicados) + ' adjudicados')}
    ${k('Observaciones', fmtInt(R.obs_total), fmtInt(R.obs_e) + ' E · ' + fmtInt(R.obs_d) + ' D', 'acc')}
    ${k('Expedientes con precios', fmtInt(R.contratos_con_precios), 'con BC3 extraído')}
    ${R.baja ? k('Baja mediana de adjudicación', fmtN((1 - R.baja.med) * 100) + ' %', 'n=' + fmtInt(R.baja.n) + ' · P25–P75 ' + fmtN((1 - R.baja.p75) * 100) + '–' + fmtN((1 - R.baja.p25) * 100) + ' %', 'acc') : ''}
    ${k('Conceptos', fmtInt(R.items), fmtInt(n3) + ' con n ≥ 3 (E)', 'green')}
    ${k('Documentos', fmtInt(R.docs_total), fmtInt(R.docs_ok) + ' con texto ok')}
    ${k('Estadísticas', fmtInt(R.stats), 'concepto × ámbito × evidencia')}
    ${k('Evidencias', fmtInt(R.evidencias), 'fragmento por observación')}
  </div>

  <div class="grid2">
    <div class="card"><h3>Observaciones por año</h3>${vbarsHTML(byYear, { labels: false })}</div>
    <div class="card"><h3>Observaciones por familia</h3>${hbarsHTML(fams)}</div>
  </div>
  <div class="grid2">
    <div class="card"><h3>Provincias · nº observaciones</h3>${hbarsHTML(provs)}</div>
    <div class="card">
      <h3>Por dónde empezar</h3>
      <div class="pill-row">
        <a class="btn on" href="#/buscar">Buscar conceptos →</a>
        <a class="btn" href="#/agrupar">Constructor de estadísticas →</a>
        <a class="btn" href="#/explorar">Explorar catálogo →</a>
        <a class="btn" href="#/proyectos">Expedientes →</a>
      </div>
      <p class="small muted">Buscar: escribe un concepto, familia o código (p. ej. <i>hormigón</i>, <i>tubería acero</i>, <i>m²</i>),
        ordena por n, mediana o media y abre la ficha para ver su distribución, su evolución por año y por provincia.</p>
      <p class="small muted">Constructor: elige dimensión (familia, provincia, año, unidad, concepto), métrica (n, mediana, media,
        P25, P75, IQR…) y filtros; obtén tabla y gráfico y descarga CSV.</p>
      <p class="small muted">Datos completos: <a href="https://github.com/Ntizar/InfraMetrics/tree/main/datos" target="_blank" rel="noopener">datos/*.csv</a>
        · <a href="visor.json" target="_blank" rel="noopener">visor.json</a>
        · <a href="https://github.com/Ntizar/InfraMetrics" target="_blank" rel="noopener">GitHub</a></p>
    </div>
  </div>`;
}

/* ------------------------------ BUSCAR ------------------------------ */
function searchItems(s) {
  const toks = norm(s.q || '').split(/\s+/).filter(Boolean);
  const out = [];
  for (const it of ITEMS) {
    if (s.fam && it.fam !== s.fam) continue;
    if (s.unit && it.unit !== s.unit) continue;
    if (s.spec && it.spec !== (s.spec === '1')) continue;
    const st = itemStats(it.i, s.cat);
    const n = st ? st.n : 0;
    if (s.minn && n < s.minn) continue;
    let sc = 0;
    if (toks.length) {
      let ok = true;
      for (const t of toks) {
        let ts = 0;
        if (it.nn === t) ts = 160;
        else if (it.nn.startsWith(t)) ts = 95;
        else if (it.nn.includes(t)) ts = 45;
        if (it.nc.includes(t)) ts = Math.max(ts, 30);
        if (it.nf.includes(t)) ts = Math.max(ts, 12);
        if (it.nd && it.nd.includes(t)) ts = Math.max(ts, 28);
        if (!ts) { ok = false; break; }
        sc += ts;
      }
      if (!ok) continue;
    }
    out.push({ it, st, n, sc });
  }
  const key = s.sort || 'rel';
  const dir = s.dir === 'asc' ? 1 : -1;
  const num = (x) => (x == null ? -Infinity : x);
  out.sort((a, b) => {
    let d = 0;
    if (key === 'rel') {
      d = (b.sc - a.sc) || (b.n - a.n) || (num(b.st && b.st.median) - num(a.st && a.st.median));
      return d; // rel siempre descendente
    }
    if (key === 'name') d = a.it.name.localeCompare(b.it.name, 'es');
    else if (key === 'fam') d = a.it.fam.localeCompare(b.it.fam, 'es');
    else if (key === 'unit') d = a.it.unit.localeCompare(b.it.unit, 'es');
    else if (key === 'n') d = a.n - b.n;
    else if (key === 'contr') d = num(a.st && a.st.contracts) - num(b.st && b.st.contracts);
    else if (key === 'median') d = num(a.st && a.st.median) - num(b.st && b.st.median);
    else if (key === 'p25') d = num(a.st && a.st.p25) - num(b.st && b.st.p25);
    else if (key === 'p75') d = num(a.st && a.st.p75) - num(b.st && b.st.p75);
    else if (key === 'iqr') d = num(a.st && a.st.iqr) - num(b.st && b.st.iqr);
    else if (key === 'mean') d = num(a.st && a.st.mean) - num(b.st && b.st.mean);
    if (d === 0) d = b.n - a.n;
    return dir * d;
  });
  return out;
}

function viewBuscar(q) {
  SQ = {
    q: q.q || '', fam: q.fam || '', unit: q.unit || '',
    minn: +(q.minn || 0), cat: q.cat || 'E', spec: q.spec || '',
    sort: q.sort || 'rel', dir: q.dir || 'desc', limit: 100,
  };
  const famOpts = '<option value="">Todas</option>' + D.familias.slice().sort((a, b) => a.localeCompare(b, 'es')).map((f) => `<option value="${esc(f)}" ${f === SQ.fam ? 'selected' : ''}>${esc(f)}</option>`).join('');
  const unitOpts = '<option value="">Todas</option>' + D.unidades.filter(Boolean).map((u) => `<option value="${esc(u)}" ${u === SQ.unit ? 'selected' : ''}>${esc(u)}</option>`).join('');
  const minOpts = [0, 3, 10, 30, 100, 300].map((n) => `<option value="${n}" ${n === SQ.minn ? 'selected' : ''}>${n === 0 ? 'cualquiera' : '≥ ' + n}</option>`).join('');
  const catOpts = `<option value="E" ${SQ.cat === 'E' ? 'selected' : ''}>E (precio de proyecto)</option>
    <option value="all" ${SQ.cat === 'all' ? 'selected' : ''}>E + D (todas)</option>
    <option value="D" ${SQ.cat === 'D' ? 'selected' : ''}>D (estimado por baja)</option>`;
  const pHit = /(peon|oficial|aprendiz|ayudante|cuadrilla|capataz|maquinista|ingenier|arquitect|tecnico|topograf|encargado|gremio|por hora|hora)/i.test(SQ.q || '');
  return `
  <div class="searchbox"><span class="mg">⌕</span>
    <input id="q" placeholder="Escribe lo que buscas: «hormigón HA-25», «excavación», «tubería de acero»…" value="${esc(SQ.q)}" autofocus autocomplete="off" spellcheck="false">
  </div>
  ${pHit ? `<div class="banner" style="margin-top:8px"><div class="t">¿Buscas el precio de la hora de personal?</div>
    Hay una vista con €/h por categoría y gremio, de peón a ingeniero, con la cuota empresa. <a class="btn sm" href="#/personal">Abrir Personal ⚒</a></div>` : ''}
  <details class="adv"><summary>Filtros opcionales: familia, unidad, nº de precios…</summary>
    <div class="filters">
      <label class="fld">Familia<select id="f-fam">${famOpts}</select></label>
      <label class="fld">Unidad<select id="f-unit">${unitOpts}</select></label>
      <label class="fld">Nº de precios<select id="f-minn">${minOpts}</select></label>
      <label class="fld">Evidencia<select id="f-cat">${catOpts}</select></label>
      <label class="fld">Concepto<select id="f-spec">
        <option value="" ${SQ.spec === '' ? 'selected' : ''}>todos</option>
        <option value="1" ${SQ.spec === '1' ? 'selected' : ''}>específicos (con atributos)</option>
        <option value="0" ${SQ.spec === '0' ? 'selected' : ''}>genéricos</option>
      </select></label>
    </div>
  </details>
  <div class="small muted" id="res-count" style="margin:6px 0"></div>
  <div id="search-res"></div>
  <p class="note" style="margin-top:8px">Toca una fila para abrir la ficha: distribución, evolución, territorio y composición típica.
    Los importes son € por unidad del concepto. <b>E</b> = precio de proyecto (BC3 de licitación); <b>D</b> = estimado por baja global.</p>`;
}

function syncSearchURL() {
  const q = {};
  if (SQ.q) q.q = SQ.q;
  if (SQ.fam) q.fam = SQ.fam;
  if (SQ.unit) q.unit = SQ.unit;
  if (SQ.minn) q.minn = SQ.minn;
  if (SQ.cat && SQ.cat !== 'E') q.cat = SQ.cat;
  if (SQ.spec) q.spec = SQ.spec;
  if (SQ.sort && SQ.sort !== 'rel') q.sort = SQ.sort;
  if (SQ.dir && SQ.dir !== 'desc') q.dir = SQ.dir;
  try { history.replaceState(null, '', buildHash('buscar', q)); } catch (e) { /* file:// */ }
}

function renderSearchResults() {
  if (!SQ || !$('#search-res')) return;
  const cnt = $('#res-count');
  const sinNada = !SQ.q && !SQ.fam && !SQ.unit && !SQ.minn && !SQ.spec && SQ.cat === 'E';
  if (sinNada) {
    if (cnt) cnt.textContent = '';
    const fams = D.familias.slice().sort((a, b) => a.localeCompare(b, 'es'));
    $('#search-res').innerHTML = `<div class="card" style="margin-top:6px">
      <h3>Empieza por aquí</h3>
      <p class="small muted">Escribe arriba lo que necesitas presupuestar, o elige un ejemplo:</p>
      <div class="chips">${EJEMPLOS.map((e) => `<a class="chip" href="${buildHash('buscar', { q: e })}">${esc(e)}</a>`).join('')}</div>
      <p class="small muted" style="margin-top:12px">O entra por familia (orden alfabético):</p>
      <div class="chips">${fams.map((f) => `<a class="chip" href="${buildHash('buscar', { fam: f })}">${esc(f)}</a>`).join('')}</div>
      <p class="small muted" style="margin-top:12px">También puedes <a href="#/personal">buscar el precio de la hora de personal</a> (de peón a ingeniero).</p>
    </div>`;
    return;
  }
  const res = searchItems(SQ);
  if (cnt) {
    const hayFiltro = SQ.fam || SQ.unit || SQ.minn || SQ.spec || SQ.cat !== 'E';
    cnt.innerHTML = `${res.length.toLocaleString('es-ES')} conceptos · ${res.reduce((a, r) => a + r.n, 0).toLocaleString('es-ES')} precios`
      + (hayFiltro ? ` · <a class="chip" href="${buildHash('buscar', { q: SQ.q })}">Quitar filtros ✕</a>` : '');
  }
  const rows = res.slice(0, SQ.limit);
  const th = (key, label, num) => {
    const on = SQ.sort === key;
    const arrow = on ? (SQ.dir === 'asc' ? ' ▲' : ' ▼') : '';
    return `<th data-sort="${key}" class="${num ? 'num' : ''} ${on ? 'sorted' : ''}">${label}${arrow}</th>`;
  };
  let h = '';
  if (!res.length) {
    h = `<div class="card"><div class="empty" style="padding:22px 0">Nada con «${esc(SQ.q)}»${SQ.fam ? ' en la familia ' + esc(SQ.fam) : ''}. Prueba con otra palabra o con menos filtros.</div>
      <div class="chips" style="justify-content:center">${EJEMPLOS.map((e) => `<a class="chip" href="${buildHash('buscar', { q: e })}">${esc(e)}</a>`).join('')}</div>
      <p class="small muted" style="text-align:center;margin-top:8px">¿Buscabas el precio de la hora de personal? <a href="#/personal">Ir a Personal ⚒</a></p></div>`;
  } else {
    h = `<div class="tbl-wrap"><table class="tbl"><thead><tr>
      ${th('name', 'Concepto')}${th('unit', 'Ud')}${th('median', 'Precio mediana', 1)}
      ${th('p25', 'Rango habitual (P25–P75)', 1)}${th('n', 'Nº precios', 1)}${th('contr', 'Expedientes', 1)}
    </tr></thead><tbody>` + rows.map((r) => {
      const st = r.st;
      const gen = r.it.spec ? '' : '<span class="tag" style="margin-left:6px" title="Concepto genérico: agrupa partidas de la familia y unidad sin atributos discriminantes (HA-25, DN300…)">genérico</span>';
      return `<tr class="click" data-i="${r.it.i}">
        <td><div class="nm">${esc(r.it.name)}${gen}</div><div class="cd">${esc(r.it.code)}</div>${r.it.desc ? `<div class="small muted" style="max-width:560px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="${esc(r.it.desc)}">${esc(r.it.desc)}</div>` : ''}<div style="margin-top:3px"><span class="tag">${esc(r.it.fam)}</span></div></td>
        <td>${esc(r.it.unit || '—')}</td>
        <td class="num"><b>${st ? fmtN(st.median) + ' €' : '—'}</b></td>
        <td class="num">${st ? fmtN(st.p25) + ' – ' + fmtN(st.p75) + ' €' : '—'}</td>
        <td class="num">${r.n ? fmtInt(r.n) : '—'}</td>
        <td class="num">${st && st.contracts != null ? fmtInt(st.contracts) : '—'}</td>
      </tr>`;
    }).join('') + `</tbody></table></div>`;
    if (res.length > rows.length) {
      h += `<div style="text-align:center;margin-top:10px"><button class="btn" data-act="more">Mostrar más (${Math.min(300, res.length - rows.length)} de ${fmtInt(res.length - rows.length)})</button></div>`;
    }
  }
  const box = $('#search-res');
  box.innerHTML = h;
}

function wireBuscar() {
  const inp = $('#q');
  if (!inp) return;
  inp.oninput = () => {
    SQ.q = inp.value; SQ.limit = 100;
    syncSearchURL();
    renderSearchResults();
  };
  const view = $('#view');
  view.onclick = (e) => {
    const th = e.target.closest('th[data-sort]');
    if (th) {
      const k = th.dataset.sort;
      if (SQ.sort === k) SQ.dir = SQ.dir === 'desc' ? 'asc' : 'desc';
      else { SQ.sort = k; SQ.dir = (k === 'name' || k === 'fam' || k === 'unit') ? 'asc' : 'desc'; }
      syncSearchURL();
      renderSearchResults();
      return;
    }
    const more = e.target.closest('[data-act="more"]');
    if (more) { SQ.limit += 300; renderSearchResults(); return; }
    const tr = e.target.closest('tr[data-i]');
    if (tr && $('#search-res').contains(tr)) {
      const qs = new URLSearchParams();
      if (SQ.cat && SQ.cat !== 'E') qs.set('cat', SQ.cat);
      location.hash = '#/stats/' + tr.dataset.i + (qs.toString() ? '?' + qs.toString() : '');
    }
  };
  renderSearchResults();
}

/* ------------------------------ FICHA / ESTADÍSTICAS ------------------------------ */
function groupStats(arr, keyFn) {
  const m = new Map();
  for (const o of arr) {
    const k = keyFn(o);
    let g = m.get(k);
    if (!g) { g = { vals: [], cs: new Set() }; m.set(k, g); }
    g.vals.push(o[0]); g.cs.add(o[4]);
  }
  const out = [];
  for (const [k, g] of m) out.push({ k, st: statsOf(g.vals, g.cs.size) });
  return out;
}

function srcLinks(c, doc) {
  const out = [];
  if (/^https?:\/\//i.test(doc?.[1])) out.push(`<a href="${esc(doc[1])}" target="_blank" rel="noopener" style="color:var(--acc)">documento original ↗</a>`);
  if (/^https?:\/\//i.test(c?.url)) out.push(`<a href="${esc(c.url)}" target="_blank" rel="noopener" style="color:var(--acc)">ficha del expediente ↗</a>`);
  return out.join(' · ');
}

function evHTML(e, it) {
  const c = e[3] >= 0 ? CONTRACTS[e[3]] : null;
  const doc = e[4] >= 0 ? DOCS[e[4]] : null;
  const links = srcLinks(c, doc);
  const extra = doc && doc[0] ? `<span class="muted small">${esc(doc[0].slice(0, 70))}${e[5] ? ' · pág. ' + e[5] : ''}</span>` : '';
  return `<div class="evg"><div class="eh"><b>${esc(fmtN(e[1]))} €</b><span>${esc(it.unit)}</span>${extra}</div><pre>${esc(e[2])}</pre>${links ? `<div class="small" style="margin-top:4px">${links}</div>` : ''}</div>`;
}

function statTableHTML(st) {
  const row = (k, v) => `<tr><td class="muted">${k}</td><td class="num">${v}</td></tr>`;
  return `<table class="tbl"><tbody>
    ${row('Observaciones (n)', fmtInt(st.n))}
    ${row('Expedientes', st.contracts != null ? fmtInt(st.contracts) : '—')}
    ${row('Media', fmtN(st.mean))}
    ${row('Desviación típica', fmtN(st.std))}
    ${row('CV (σ/μ)', fmtPct(st.cv))}
    ${row('Mínimo', fmtN(st.min))}
    ${row('P10', fmtN(st.p10))}
    ${row('P25', fmtN(st.p25))}
    ${row('Mediana', fmtN(st.median))}
    ${row('P75', fmtN(st.p75))}
    ${row('P90', fmtN(st.p90))}
    ${row('Máximo', fmtN(st.max))}
    ${row('IQR (P75−P25)', fmtN(st.iqr))}
  </tbody></table>`;
}

function altItems(idx) {
  const it = ITEMS[idx];
  const cand = [];
  for (const o of ITEMS) {
    if (o.i === idx || o.famIdx !== it.famIdx || o.unit !== it.unit || !ITEM_NE[o.i]) continue;
    cand.push(o);
  }
  cand.sort((a, b) => ITEM_NE[b.i] - ITEM_NE[a.i]);
  const out = [];
  for (const o of cand.slice(0, 14)) {
    const st = itemStats(o.i, 'E');
    if (!st || !st.n) continue;
    out.push({ it: o, st, n: st.n });
  }
  out.sort((a, b) => b.n - a.n);
  return out.slice(0, 8);
}

function viewStats(q, parts) {
  const idx = parts[1] !== undefined ? +parts[1] : NaN;
  if (!ITEMS[idx]) {
    return `<div class="card"><h2>Estadísticas por concepto</h2>
      <p class="muted">Elige un concepto en <a href="#/buscar" style="color:var(--acc)">Buscar</a> o entra en uno de estos:</p>
      <div class="pill-row">
        <a class="btn on" href="#/buscar?q=hormigon">hormigón</a>
        <a class="btn" href="#/buscar?q=excavacion">excavación</a>
        <a class="btn" href="#/buscar?q=tuberia">tubería</a>
        <a class="btn" href="#/buscar?q=asfalto">asfalto</a>
        <a class="btn" href="#/buscar?q=alumbrado">alumbrado</a>
      </div>
      <p class="small muted">O usa el <a href="#/agrupar" style="color:var(--acc)">constructor de estadísticas</a> para agrupar por familia, provincia o año.</p>
    </div>`;
  }
  const it = ITEMS[idx];
  const f = fDeQ(q);
  const arr = filterObs(OBS[idx], f);
  const st = arr.length ? statsOf(arr.map((o) => o[0]), new Set(arr.map((o) => o[4])).size) : null;
  const total = OBS[idx].length;
  const comp = (COMP && COMP[idx]) || null;
  const KINDC = { material: 'Material', mano_de_obra: 'Mano de obra', maquinaria: 'Maquinaria', porcentaje: '%', unidad_de_obra: 'Partida' };
  let compBlock = '';
  if (comp) {
    const carr = comp[2] || [];
    const esPct = (c) => c[5] === 'porcentaje';
    const csum = carr.reduce((s, c) => s + (!esPct(c) && c[2] ? c[2] * c[3] * c[4] : 0), 0);
    compBlock = `<div class="card" style="margin-top:10px"><h3>Composición típica <span class="muted" style="font-weight:400;font-size:11.5px">· desglose BC3 (~D) · mismo desglose en ${comp[0]} de ${comp[1]} expedientes</span></h3>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Componente</th><th>Tipo</th><th>Ud</th><th class="num">Precio</th><th class="num">Rend.</th><th class="num">Aporte</th></tr></thead><tbody>
    ${carr.map((c) => `<tr><td>${esc(c[0])}</td><td class="small">${esc(KINDC[c[5]] || c[5] || '')}</td><td>${esc(c[1] || '—')}</td><td class="num">${c[2] ? fmtN(c[2]) : '—'}</td><td class="num">${esPct(c) ? (c[3] * c[4] * 100).toFixed(1) + ' %' : fmtN(c[3] * c[4])}</td><td class="num">${!esPct(c) && c[2] ? fmtN(c[2] * c[3] * c[4]) : '—'}</td></tr>`).join('')}
    </tbody></table></div>
    <p class="small muted">Aporte = precio básico × factor × rendimiento (BC3). Suma de aportes directos: ${fmtN(csum)} €. Los porcentajes (%) se aplican sobre la suma del resto.</p></div>`;
  }
  const alts = altItems(idx);
  const altBlock = alts.length ? `<div class="card" style="margin-top:12px"><h3>Alternativas <span class="muted" style="font-weight:400;font-size:11.5px">· misma familia (${esc(it.fam)}) y unidad (${esc(it.unit || '—')}), con observaciones de proyecto</span></h3>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Concepto</th><th class="num">n</th><th class="num">Expedientes</th><th class="num">Mediana</th><th class="num">P25 – P75</th></tr></thead><tbody>
    ${alts.map((r) => `<tr><td><a href="#/stats/${r.it.i}" style="color:inherit;text-decoration:underline dotted">${esc(r.it.name)}</a></td><td class="num">${fmtInt(r.n)}</td><td class="num">${r.st && r.st.contracts != null ? fmtInt(r.st.contracts) : '—'}</td><td class="num"><b>${r.st ? fmtN(r.st.median) : '—'}</b></td><td class="num">${r.st ? fmtShort(r.st.p25) + ' – ' + fmtShort(r.st.p75) : '—'}</td></tr>`).join('')}
    </tbody></table></div></div>` : '';

  let body = '';
  if (!st) {
    body = `<div class="empty" style="padding:30px 0">Sin observaciones con estos filtros (el concepto tiene ${fmtInt(total)} observaciones en total).</div>`;
  } else {
    const byYear = groupStats(arr, (o) => YEARS[o[2]]).sort((a, b) => a.k - b.k);
    const byProv = groupStats(arr, (o) => o[1]).sort((a, b) => b.st.n - a.st.n);
    const byCat = groupStats(arr, (o) => CATS[o[3]]);

    const tile = (k, v, cls) => `<div class="tile ${cls || ''}"><div class="k">${k}</div><div class="v">${v}</div></div>`;

    body = `
    <div class="tiles">
      ${tile('n obs', fmtInt(st.n))}
      ${tile('Expedientes', st.contracts != null ? fmtInt(st.contracts) : '—')}
      ${tile('Mediana', fmtN(st.median) + ' €', 'main')}
      ${tile('Media', fmtN(st.mean) + ' €')}
      ${tile('P25 – P75', fmtShort(st.p25) + ' – ' + fmtShort(st.p75))}
      ${tile('Mín – Máx', fmtShort(st.min) + ' – ' + fmtShort(st.max))}
      ${tile('IQR', fmtN(st.iqr))}
      ${tile('CV', fmtPct(st.cv))}
    </div>
    <div class="grid2">
      <div class="card"><h3>Distribución</h3>${boxSVG(st)}</div>
      <div class="card"><h3>Histograma</h3>${histSVG(arr.map((o) => o[0]))}</div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Mediana por año</h3>${vbarsHTML(byYear.map((g) => ({ l: String(g.k), v: g.st.median, t: g.k + ': n=' + g.st.n + ' · mediana ' + fmtN(g.st.median) + ' · media ' + fmtN(g.st.mean) })), { labels: false })}
        <div class="tbl-wrap" style="margin-top:8px;max-height:240px"><table class="tbl"><thead><tr><th>Año</th><th class="num">n</th><th class="num">Mediana</th><th class="num">Media</th><th class="num">Mín</th><th class="num">Máx</th></tr></thead><tbody>
        ${byYear.map((g) => `<tr><td>${g.k}</td><td class="num">${fmtInt(g.st.n)}</td><td class="num">${fmtN(g.st.median)}</td><td class="num">${fmtN(g.st.mean)}</td><td class="num">${fmtN(g.st.min)}</td><td class="num">${fmtN(g.st.max)}</td></tr>`).join('')}
        </tbody></table></div>
      </div>
      <div class="card"><h3>Mediana por provincia</h3>
        ${hbarsHTML(byProv.slice(0, 14).map((g) => ({ l: D.provincias[g.k][1], v: g.st.median, f: fmtShort, t: D.provincias[g.k][1] + ': n=' + g.st.n + ' · mediana ' + fmtN(g.st.median) + ' · media ' + fmtN(g.st.mean) })))}
        <div class="tbl-wrap" style="margin-top:8px;max-height:240px"><table class="tbl"><thead><tr><th>Provincia</th><th class="num">n</th><th class="num">Mediana</th><th class="num">Media</th></tr></thead><tbody>
        ${byProv.map((g) => `<tr><td>${esc(D.provincias[g.k][1])}</td><td class="num">${fmtInt(g.st.n)}</td><td class="num">${fmtN(g.st.median)}</td><td class="num">${fmtN(g.st.mean)}</td></tr>`).join('')}
        </tbody></table></div>
      </div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Estadísticas completas</h3>${statTableHTML(st)}</div>
      <div class="card"><h3>Evidencia</h3>
        ${(D.evidencias || []).filter((e) => e[0] === idx).map((e) => `${evHTML(e, it)}`).join('') || '<div class="empty">Sin muestra de evidencia para este concepto.<br>El fragmento de las ${fmtInt(D.resumen.obs_total)} observaciones está en <a href="https://github.com/Ntizar/InfraMetrics/blob/main/datos/evidencias.csv" target="_blank" rel="noopener" style="color:var(--acc)">datos/evidencias.csv</a>.</div>'}
        <div class="chips" style="margin-top:8px">${byCat.map((g) => `<span class="chip">${esc(g.k)}: <b>${fmtInt(g.st.n)}</b> obs · mediana <b>${fmtN(g.st.median)}</b></span>`).join('')}</div>
      </div>
    </div>
    <div class="card" style="margin-top:12px">
      <h3>Observaciones <span class="muted" style="font-weight:400;font-size:12px">· cada fila con su precio y su enlace al original</span></h3>
      <div id="obs-table"></div>
    </div>
    <div class="pill-row" style="margin-top:12px">
      <button class="btn sm" data-act="csv">Descargar CSV filtrado</button>
      <a class="btn sm" href="#/comparar?s=${idx}">Comparar con otro →</a>
      <a class="btn sm" href="#/agrupar?fam=${encodeURIComponent(it.fam)}">Agrupar por todas las familias →</a>
    </div>`;
  }

  return `
  <div class="small" style="margin-bottom:6px"><a href="#/buscar" style="color:var(--dim)">← Buscar</a></div>
  <h2 style="margin-bottom:4px">${esc(it.name)}</h2>
  <div class="chips">
    <span class="chip">código <b>${esc(it.code)}</b></span>
    <a class="chip" href="#/buscar?fam=${encodeURIComponent(it.fam)}">familia <b>${esc(it.fam)}</b></a>
    <span class="chip">unidad <b>${esc(it.unit || '—')}</b></span>
    <span class="chip">n total <b>${fmtInt(total)}</b></span>
    <span class="chip ${it.spec ? 'acc' : ''}" title="${it.spec ? 'Tiene atributo discriminante (resistencia, DN, espesor…)' : 'Agrupa partidas de la familia y unidad sin atributos discriminantes'}">${it.spec ? 'concepto específico' : 'concepto genérico'}</span>
  </div>
  ${it.desc ? `<div class="card" style="margin:10px 0 0"><div class="small muted">Descripción más habitual en los BC3${it.ndesc ? ' · ' + fmtInt(it.ndesc) + ' descripciones distintas' : ''}</div><div style="margin-top:4px;font-size:14.5px;line-height:1.5">${esc(it.desc)}${it.desc.length >= 170 ? '…' : ''}</div></div>` : ''}
  ${compBlock}
  <div class="pill-row" style="margin:8px 0 0">
    <label class="fld">Cantidad en el presupuesto<input id="cante" type="number" min="0" step="any" value="1" style="width:96px"></label>
    <button class="btn on" data-act="addcesta">Añadir al presupuesto</button>
    <a class="btn" href="#/presupuesto">Ver presupuesto (${cestaCodigos().length}) →</a>
  </div>
  ${it.spec ? '' : '<div class="banner"><div class="t">Concepto genérico</div><div class="small muted">Agrupa todas las partidas de la familia <b>' + esc(it.fam) + '</b> con unidad <b>' + esc(it.unit || '—') + '</b> que no traen atributos discriminantes (HA-25, DN300, espesor…). Por eso el rango puede ser muy amplio: usa la mediana, mira la evidencia y contrasta con conceptos específicos de la misma familia.</div></div>'}
  ${filtrosHTML(q)}
  ${body}
  ${altBlock}`;
}

function renderObsTable(idx) {
  const el = $('#obs-table');
  if (!el || !ITEMS[idx]) return;
  const it = ITEMS[idx];
  const { q } = parseHash();
  const arr = filterObs(OBS[idx], fDeQ(q || {}));
  const key = OBSV.sort;
  const val = (o) => key === 'price' ? o[0] : key === 'year' ? YEARS[o[2]] : key === 'prov' ? D.provincias[o[1]][1] : (CONTRACTS[o[4]] ? CONTRACTS[o[4]].title : '');
  const sorted = arr.slice().sort((a, b) => {
    const va = val(a), vb = val(b);
    const d = typeof va === 'string' ? va.localeCompare(vb, 'es') : (va - vb);
    return OBSV.dir === 'asc' ? d : -d;
  });
  const rows = sorted.slice(0, OBSV.limit);
  const th = (k, l, num) => `<th data-obsort="${k}" class="${num ? 'num' : ''} ${OBSV.sort === k ? 'sorted' : ''}" style="cursor:pointer">${l}${OBSV.sort === k ? (OBSV.dir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`;
  let h = `<div class="tbl-wrap"><table class="tbl"><thead><tr>${th('price', 'Precio (€/' + esc(it.unit || 'ud') + ')', 1)}${th('year', 'Año')}${th('prov', 'Provincia')}${th('contract', 'Expediente')}<th>Ev.</th><th>Original</th></tr></thead><tbody>`;
  h += rows.map((o) => {
    const c = CONTRACTS[o[4]];
    const doc = o[5] >= 0 ? DOCS[o[5]] : null;
    const title = c ? (c.title.length > 70 ? c.title.slice(0, 70) + '…' : c.title) : '';
    const links = srcLinks(c, doc);
    return `<tr><td class="num"><b>${esc(fmtN(o[0]))}</b></td><td>${esc(YEARS[o[2]])}</td><td>${esc(D.provincias[o[1]][1])}</td><td>${esc(title)}<div class="cd">${esc(c ? c.id : '')}</div></td><td>${esc(CATS[o[3]])}</td><td class="small">${links || '—'}</td></tr>`;
  }).join('');
  h += '</tbody></table></div>';
  if (sorted.length > rows.length) h += `<div style="text-align:center;margin-top:8px"><button class="btn sm" data-act="obsmore">Mostrar 200 más (${fmtInt(sorted.length - rows.length)} restantes)</button></div>`;
  if (!sorted.length) h = '<div class="empty">Sin observaciones con estos filtros.</div>';
  el.innerHTML = h;
}

function wireStats(idStr) {
  const idx = +idStr;
  const view = $('#view');
  if (OBSV.idx !== idx) OBSV = { idx, sort: 'price', dir: 'desc', limit: 100 };
  renderObsTable(idx);
  view.onclick = (e) => {
    if (e.target.closest('[data-act="obsmore"]')) { OBSV.limit += 200; renderObsTable(idx); return; }
    const oth = e.target.closest('th[data-obsort]');
    if (oth) {
      const k = oth.dataset.obsort;
      if (OBSV.sort === k) OBSV.dir = OBSV.dir === 'desc' ? 'asc' : 'desc';
      else { OBSV.sort = k; OBSV.dir = (k === 'prov' || k === 'contract') ? 'asc' : 'desc'; }
      OBSV.limit = 100;
      renderObsTable(idx);
      return;
    }
    const ac = e.target.closest('[data-act="addcesta"]');
    if (ac) {
      const qe = $('#cante');
      const qty = qe ? (+qe.value || 1) : 1;
      addCesta(ITEMS[idx].code, qty);
      ac.textContent = '✓ añadido al presupuesto';
      setTimeout(() => { if (ac.isConnected) ac.textContent = 'Añadir al presupuesto'; }, 1200);
      return;
    }
    const b = e.target.closest('[data-act="csv"]');
    if (!b) return;
    const it = ITEMS[idx];
    const { q } = parseHash();
    const f = fDeQ(q);
    const arr = filterObs(OBS[idx], f);
    const rows = [['concepto', 'codigo', 'familia', 'unidad', 'anio', 'provincia', 'evidencia', 'precio', 'expediente', 'url_expediente', 'documento', 'url_documento']];
    for (const o of arr) {
      const c = CONTRACTS[o[4]];
      const doc = o[5] >= 0 ? DOCS[o[5]] : null;
      rows.push([it.name, it.code, it.fam, it.unit, YEARS[o[2]], D.provincias[o[1]][1], CATS[o[3]], o[0], c ? c.id : '', c ? c.url : '', doc ? doc[0] : '', doc ? doc[1] : '']);
    }
    downloadCSV('inframetrics_' + it.code + '.csv', rows);
  };
}

/* ------------------------------ PRESUPUESTO (cesta) ------------------------------ */
function cestaGet() {
  try {
    const a = JSON.parse(localStorage.getItem('im-cesta') || '[]');
    return Array.isArray(a) ? a.filter((x) => x && x.code) : [];
  } catch (e) { return []; }
}
function cestaSet(a) {
  try { localStorage.setItem('im-cesta', JSON.stringify(a)); } catch (e) {}
}
function cestaCodigos() { return cestaGet().map((x) => x.code); }
function addCesta(code, qty) {
  const a = cestaGet();
  const ent = a.find((x) => !x.propia && x.code === code);
  if (ent) ent.qty = (+ent.qty || 0) + (+qty || 0);
  else a.push({ code, qty: +qty || 1 });
  cestaSet(a);
  renderNav(parseHash().parts[0] || 'resumen');
}
function muestra(i) {
  const grupos = new Map(), fuentes = [];
  for (const o of OBS[i]) {
    const [precio, provincia, anio, cat, contrato, doc] = o;
    if (CATS[cat] !== 'E' || !(precio > 0) || !CONTRACTS[contrato] || !DOCS[doc]?.[1]) continue;
    if (+BU.p >= 0 && provincia !== +BU.p) continue;
    if (BU.y && YEARS[anio] !== +BU.y) continue;
    if (!grupos.has(contrato)) grupos.set(contrato, []);
    grupos.get(contrato).push(precio);
    fuentes.push(o);
  }
  const valores = [...grupos.values()].map(v => statsOf(v).median);
  return { fuentes, st: statsOf(valores, valores.length) };
}

const cent = n => Math.round((n + Number.EPSILON) * 100) / 100;
const proyecto = { nombre: 'Nuevo proyecto', gg: 0, bi: 0, iva: 0, escenario: 'median' };
try { Object.assign(proyecto, JSON.parse(localStorage.getItem('im-obra') || '{}')); } catch {}
function guardarObra() {
  localStorage.setItem('im-obra', JSON.stringify(proyecto));
}
function calcularObra() {
  const catalogo = new Map(ITEMS.map(it => [it.code, it]));
  const filas = cestaGet().map(ent => {
    const it = ent.propia || catalogo.get(ent.code);
    const {fuentes, st} = it && !ent.propia ? muestra(it.i) : {fuentes: [], st: null};
    const precio = ent.manual ?? (st && st.n >= 3 && it.unit && it.unit !== '%' ? st[proyecto.escenario] : null);
    return { ...ent, it, fuentes, st, precio, importe: precio == null ? null : cent(precio * ent.qty) };
  });
  const pem = cent(filas.reduce((s,f) => s + (f.importe ?? 0), 0));
  const gg = cent(pem * proyecto.gg / 100), bi = cent(pem * proyecto.bi / 100);
  const base = cent(pem + gg + bi), iva = cent(base * proyecto.iva / 100);
  return { filas, pem, gg, bi, base, iva, total: cent(base + iva), pendientes: filas.filter(f => f.precio == null).length };
}
function viewPresupuesto() {
  const {filas, pem, gg, bi, base, iva, total, pendientes} = calcularObra();
  const opcion = (v, t, actual) => `<option value="${v}" ${String(v)===String(actual)?'selected':''}>${esc(String(t))}</option>`;
  const campo = (k,t) => `<label class="fld">${t} %<input type="number" min="0" max="100" step="any" style="width:82px" data-obra="${k}" value="${proyecto[k]}"></label>`;
  const euros = n => n == null ? 'Pendiente' : fmtN(n)+' €';
  return `<h2>Presupuesto de obra</h2>
  <div class="card"><div class="pill-row">
  <label class="fld">Proyecto<input data-obra="nombre" value="${esc(proyecto.nombre)}"></label>
  <label class="fld">Ámbito<select id="bup">${opcion(-1,'España',BU.p)}${D.provincias.map((p,i)=> i ? opcion(i,p[1],BU.p):'').join('')}</select></label>
  <label class="fld">Año<select id="buy">${opcion('','Todos',BU.y)}${YEARS.filter(y=>y>=1995 && y<=new Date().getFullYear()).reverse().map(y=>opcion(y,y,BU.y)).join('')}</select></label>
  <label class="fld">Escenario<select data-obra="escenario">${[['p25','P25 · bajo'],['median','Mediana'],['p75','P75 · alto']].map(([k,t])=>opcion(k,t,proyecto.escenario)).join('')}</select></label></div>
  <p class="small muted">Precios de proyecto E en euros nominales. Cada expediente aporta su mediana. Se requieren tres expedientes para valorar automáticamente. Comprueba las especificaciones en los originales. Los precios manuales se mantienen al cambiar de ámbito.</p>
  <input id="partida" type="search" style="width:100%" placeholder="Añadir partida del ámbito elegido · busca excavación, acero, tubería…" aria-label="Buscar partida">
  <div id="hallazgos"></div>
  <details id="madrid" style="margin:14px 0"><summary><b>Madrid · partidas originales por obra</b></summary><section>Cargando…</section></details>
  <details><summary>Crear una partida propia</summary><form id="propia" class="pill-row">
  <input name="nombre" required maxlength="240" placeholder="Descripción">
  <input name="unidad" required maxlength="20" placeholder="Unidad">
  <input name="precio" required type="number" step="any" min="0" placeholder="Precio unitario">
  <button class="btn">Añadir partida</button></form></details></div>
  <div class="tiles">${[['Ejecución material',pem],['GG + BI',cent(gg+bi)],['Base sin IVA',base],['IVA',iva],[pendientes?'Parcial · '+pendientes+' pendientes':'Total con IVA',total]].map(([k,v],i)=>`<div class="tile ${i===4?'main':''}"><div class="k">${k}</div><div class="v">${euros(v)}</div></div>`).join('')}</div>
  <div class="pill-row">${campo('gg','Gastos generales')}${campo('bi','Beneficio industrial')}${campo('iva','IVA')}</div>
  <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Concepto y fuentes</th><th>Ud</th><th>Medición</th><th>P25 – P75 · €/ud</th><th>Manual €/ud</th><th>Aplicado</th><th>Importe</th><th></th></tr></thead><tbody>
  ${filas.map((f,i)=>`<tr><td style="white-space:normal;min-width:220px"><b>${esc(f.it?.name || f.code)}</b>
  ${f.ref ? `<p>Madrid · ${esc(f.ref.expediente)} · ${esc(f.ref.fecha)} · E original ${euros(f.ref.precio)}<br>${srcLinks(f.ref,[null,f.ref.documento])}</p>` : ''}
  ${f.propia ? '' : `<details><summary>${f.st?.n || 0} expedientes · ${f.fuentes.length} registros</summary>
  ${f.fuentes.map(o=>`<p>${YEARS[o[2]]} · ${euros(o[0])} · ${esc(CONTRACTS[o[4]].title)}<br>${srcLinks(CONTRACTS[o[4]],DOCS[o[5]])}</p>`).join('')}</details>`}</td>
  <td>${esc(f.it?.unit || '—')}</td>
  ${['qty','manual'].map((k,j)=>`<td><input aria-label="${j?'Precio manual':'Medición'}" data-fila="${i}" data-clave="${k}" type="number" min="0" step="any" style="width:88px" placeholder="Auto" value="${f[k]??''}"></td>${j?'':'<td>'+(f.st?fmtN(f.st.p25)+' – '+fmtN(f.st.p75):'—')+'</td>'}`).join('')}
  <td>${euros(f.precio)}</td><td><b>${euros(f.importe)}</b></td><td><button class="btn sm" data-quitar="${i}">Quitar</button></td></tr>`).join('')}
  </tbody></table></div>
  <div class="pill-row"><button class="btn on" id="csvp">Exportar presupuesto CSV</button><button class="btn" id="limpiar">Vaciar partidas</button><a class="btn" href="#/buscar">Catálogo completo</a></div>
  <p class="small muted">Guardado en este navegador. GG y BI sobre ejecución material. IVA sobre la base. Los importes parciales excluyen las partidas pendientes.</p>`;
}

let madridDatos;
function referenciasMadrid() {
  const panel = $('#madrid');
  panel.ontoggle = async () => {
    if (!panel.open) return;
    const destino = panel.querySelector('section');
    try {
      madridDatos ??= await fetch('madrid.json').then(r=>r.json());
      destino.innerHTML = '<p class="small muted">Selección de PLACSP independiente de los filtros. Añade el precio de proyecto original como referencia fija, con medición inicial de una unidad.</p><input type="search" placeholder="Filtrar por obra, código o descripción" style="width:100%"><div></div>';
      const filtro = destino.querySelector('input');
      filtro.oninput = () => {
        const q = norm(filtro.value).trim().split(/\s+/);
        destino.querySelector('div').innerHTML = madridDatos.map((d,i)=>{
          const registros = d.partidas.map(([codigo,texto,u,precio,fecha,,,confianza],j)=>{
            const contenido = norm([d.titulo,d.expediente,codigo,texto].join(' '));
            if (!q.every(t=>contenido.includes(t))) return '';
            return `<p><button class="btn sm" data-ref="${i}:${j}">Añadir · ${fmtN(precio)} €/${esc(u)}</button> ${esc(codigo)} · ${esc(fecha)}${confianza < .5 ? ' · Revisar clasificación' : ''}<br>${esc(texto)}</p>`;
          }).filter(Boolean);
          return registros.length ? `<details ${q[0]?'open':''}><summary><b>${esc(d.titulo)}</b> · ${registros.length} partidas</summary>
          ${srcLinks(d,[null,d.documento])}${registros.join('')}</details>` : '';
        }).join('') || 'Sin coincidencias en la selección.';
      };
      filtro.oninput();
    } catch { destino.textContent='No se pudo leer la selección de Madrid.'; }
  };
}

function wirePresupuesto() {
  referenciasMadrid();
  const vista = $('#view'), previo = vista.onchange;
  vista.onchange = e => {
    const el = e.target, {obra, fila, clave} = el.dataset;
    if (el.validity && !el.validity.valid) { el.reportValidity(); return; }
    if (obra) {
      proyecto[obra] = el.type==='number' ? +el.value : el.value;
      guardarObra();
    } else if (fila != null) {
      const filas = cestaGet();
      filas[fila][clave] = clave==='manual' && !el.value ? null : +el.value;
      cestaSet(filas);
    } else {
      previo(e);
      if (el.id==='bup' || el.id==='buy') {
        proyecto.provincia = D.provincias[+BU.p]?.[0] ?? '*';
        proyecto.anio = BU.y;
        guardarObra();
      }
      return;
    }
    render();
  };
  $('#propia').onsubmit = e => {
    e.preventDefault();
    const datos = new FormData(e.target);
    const propia = {name: datos.get('nombre').trim(), unit: datos.get('unidad').trim()};
    if (!propia.name || !propia.unit) return;
    cestaSet([...cestaGet(), {code:'manual-'+Date.now(), propia, qty:1, manual:+datos.get('precio')}]);
    render();
  };
  $('#partida').oninput = e => {
    const q = norm(e.target.value.trim());
    const resultados = [];
    if (q.length>=2) for (const it of ITEMS) {
      if (!q.split(/\s+/).every(t=>it.nn.includes(t)||it.nd.includes(t)||it.nc.includes(t))) continue;
      const {st} = muestra(it.i);
      if (st) resultados.push({it,st});
    }
    $('#hallazgos').innerHTML = resultados.sort((a,b)=>b.st.n-a.st.n).slice(0,12).map(({it,st})=>
      `<p><button class="btn sm" data-sumar="${it.i}">Añadir</button> ${esc(it.name)} · ${fmtN(st.median)} €/${esc(it.unit || '?')} · ${st.n} exp.</p>`
    ).join('') || (q.length>=2?'Sin referencias. Prueba otro término o amplía el ámbito.':'');
  };
  vista.onclick = e => {
    const {sumar, quitar} = e.target.dataset;
    if (e.target.dataset.ref) {
      const [i,j] = e.target.dataset.ref.split(':');
      const {partidas,...datos} = madridDatos[i];
      const [code,name,unit,precio,fecha] = partidas[j];
      const ref = {...datos,precio,fecha};
      cestaSet([...cestaGet(), {code, propia:{name,unit}, qty:1, manual:precio, ref}]);
    } else if (sumar!=null) addCesta(ITEMS[sumar].code,1);
    else if (quitar!=null) cestaSet(cestaGet().filter((_,i)=>i!==+quitar));
    else if (e.target.id==='limpiar' && confirm('¿Vaciar las partidas?')) cestaSet([]);
    else if (e.target.id==='csvp') return exportarObra();
    else return;
    render();
  };
}
function exportarObra() {
  const r = calcularObra();
  const rows = [['Proyecto',proyecto.nombre,D.provincias[+BU.p]?.[1] || 'España',BU.y || 'Todos',proyecto.escenario],
    ['Concepto','Código','Ud','Medición','Origen','Expedientes','P25','P50','P75','Precio','Importe','Documentos PLACSP','Expediente fijo','Fecha E','SHA256','E original']];
  for (const f of r.filas) rows.push([f.it?.name,f.code,f.it?.unit,f.qty,f.ref && f.manual===f.ref.precio?'Madrid E fija':f.manual!=null?'Manual':f.precio==null?'Pendiente':'Proyecto E',
    f.ref?1:f.st?.n||0,f.st?.p25,f.st?.median,f.st?.p75,f.precio,f.importe,f.ref?.documento || [...new Set(f.fuentes.map(o=>DOCS[o[5]][1]))].join(' '),f.ref?.expediente,f.ref?.fecha,f.ref?.sha,f.ref?.precio]);
  rows.push(['PEM',r.pem],['GG',proyecto.gg+'%',r.gg],['BI',proyecto.bi+'%',r.bi],['Base',r.base],['IVA',proyecto.iva+'%',r.iva],
    [r.pendientes?'PARCIAL':'Total',r.total,'Pendientes',r.pendientes]);
  downloadCSV('inframetrics_presupuesto.csv',rows);
}

function downloadCSV(name, rows) {
  const csv = rows.map((r) => r.map((c) => {
    const s = typeof c === 'string' && /^\s*[=+@-]/.test(c) ? "'"+c : String(c ?? '');
    return /[",;\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  }).join(';')).join('\n');
  const blob = new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8;' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
}

/* ------------------------------ COMPARAR ------------------------------ */
function viewComparar(q) {
  const ids = (q.s || '').split(',').map(Number).filter((i) => ITEMS[i]);
  CS = { ids, q };
  const f = fDeQ(q);
  const items = ids.map((i) => {
    const arr = filterObs(OBS[i], f);
    return { it: ITEMS[i], st: arr.length ? statsOf(arr.map((o) => o[0]), new Set(arr.map((o) => o[4])).size) : null };
  });
  let html = `
  <div class="searchbox"><span class="mg">＋</span>
    <input id="cmp-q" placeholder="Añadir concepto a la comparación…" autocomplete="off" spellcheck="false">
    <div class="sug" id="cmp-sug" style="display:none"></div>
  </div>
  <div class="chips">${ids.length ? items.map((x) => `<span class="chip acc"><b>${esc(x.it.name.length > 60 ? x.it.name.slice(0, 60) + '…' : x.it.name)}</b><button data-act="rm" data-i="${x.it.i}" title="Quitar">×</button></span>`).join('') : '<span class="muted small">Elige dos o más conceptos para comparar.</span>'}</div>
  ${filtrosHTML(q)}`;

  if (!ids.length) {
    html += `<div class="card"><h3>Conceptos sugeridos</h3><div class="chips">
      <a class="chip" href="#/comparar?s=${idxFam('hormigones')}">Hormigones</a>
      <a class="chip" href="#/comparar?s=${idxFam('tuberias')}">Tuberías</a>
      <a class="chip" href="#/comparar?s=${idxFam('aceros')}">Aceros</a>
      <a class="chip" href="#/comparar?s=${idxFam('instalaciones_electricas')}">Instalaciones eléctricas</a>
    </div><p class="small muted">O escribe un concepto arriba y pulsa una sugerencia.</p></div>`;
    return html;
  }

  const sts = items.filter((x) => x.st).map((x) => x.st);
  const dmin = sts.length ? Math.min(...sts.map((s) => s.min)) : null;
  const dmax = sts.length ? Math.max(...sts.map((s) => s.max)) : null;

  const metrics = [
    ['n', 'Observaciones', (s) => fmtInt(s.n)],
    ['contracts', 'Expedientes', (s) => s.contracts != null ? fmtInt(s.contracts) : '—'],
    ['median', 'Mediana', (s) => fmtN(s.median)],
    ['mean', 'Media', (s) => fmtN(s.mean)],
    ['p25', 'P25', (s) => fmtN(s.p25)],
    ['p75', 'P75', (s) => fmtN(s.p75)],
    ['p10', 'P10', (s) => fmtN(s.p10)],
    ['p90', 'P90', (s) => fmtN(s.p90)],
    ['min', 'Mín', (s) => fmtN(s.min)],
    ['max', 'Máx', (s) => fmtN(s.max)],
    ['iqr', 'IQR', (s) => fmtN(s.iqr)],
    ['cv', 'CV', (s) => fmtPct(s.cv)],
  ];

  html += `<div class="tbl-wrap" style="margin-top:6px"><table class="tbl"><thead><tr><th>Métrica</th>
    ${items.map((x) => `<th class="num">${esc(x.it.name.length > 46 ? x.it.name.slice(0, 46) + '…' : x.it.name)}<div class="tiny muted">${esc(x.it.unit)}</div></th>`).join('')}
    </tr></thead><tbody>
    ${metrics.map(([k, lab, fn]) => `<tr><td class="muted">${lab}</td>${items.map((x) => `<td class="num">${x.st ? fn(x.st) : '—'}</td>`).join('')}</tr>`).join('')}
    </tbody></table></div>
    <div class="grid2" style="margin-top:12px">
    ${items.map((x) => `<div class="card"><h4>${esc(x.it.name.length > 70 ? x.it.name.slice(0, 70) + '…' : x.it.name)}</h4>${boxSVG(x.st, { dmin, dmax })}</div>`).join('')}
    </div>
    <div class="pill-row"><button class="btn sm" data-act="csv-cmp">Descargar comparación CSV</button></div>`;
  return html;
}

function idxFam(fam) {
  // encuentra 3 conceptos de una familia con más obs para sugerir comparación
  const cands = ITEMS.filter((it) => it.fam === fam)
    .map((it) => ({ i: it.i, n: (itemStats(it.i, 'E') || { n: 0 }).n }))
    .sort((a, b) => b.n - a.n).slice(0, 3).map((x) => x.i);
  return cands.join(',');
}

function wireComparar(q) {
  const inp = $('#cmp-q');
  const sug = $('#cmp-sug');
  if (inp) {
    inp.oninput = () => {
      const s = { q: inp.value, fam: '', unit: '', minn: 0, cat: 'E', sort: 'rel', dir: 'desc' };
      if (!s.q.trim()) { sug.style.display = 'none'; return; }
      const res = searchItems(s).filter((r) => !CS.ids.includes(r.it.i)).slice(0, 8);
      if (!res.length) { sug.innerHTML = '<div class="muted" style="padding:8px 12px">Sin resultados</div>'; sug.style.display = 'block'; return; }
      sug.innerHTML = res.map((r) => `<div data-add="${r.it.i}"><span>${esc(r.it.name)}</span><span class="c">${fmtInt(r.n)} obs · ${esc(r.it.unit)}</span></div>`).join('');
      sug.style.display = 'block';
    };
    inp.onblur = () => { setTimeout(() => { sug.style.display = 'none'; }, 150); };
  }
  const view = $('#view');
  view.onmousedown = (e) => {
    const d = e.target.closest('#cmp-sug [data-add]');
    if (!d) return;
    e.preventDefault();
    const id = +d.dataset.add;
    const ids = CS.ids.slice();
    if (!ids.includes(id) && ids.length < 5) ids.push(id);
    const cur = parseHash();
    go('comparar', Object.assign({}, cur.q, { s: ids.join(',') }));
  };
  view.onclick = (e) => {
    const rm = e.target.closest('[data-act="rm"]');
    if (rm) {
      const id = +rm.dataset.i;
      const ids = CS.ids.filter((x) => x !== id);
      const cur = parseHash();
      go('comparar', Object.assign({}, cur.q, { s: ids.join(',') }));
      return;
    }
    const csv = e.target.closest('[data-act="csv-cmp"]');
    if (csv) {
      const { q } = parseHash();
      const f = fDeQ(q);
      const rows = [['concepto', 'unidad', 'n', 'expedientes', 'media', 'mediana', 'p25', 'p75', 'min', 'max', 'iqr']];
      for (const id of CS.ids) {
        const arr = filterObs(OBS[id], f);
        const s = arr.length ? statsOf(arr.map((o) => o[0]), new Set(arr.map((o) => o[4])).size) : null;
        if (!s) continue;
        rows.push([ITEMS[id].name, ITEMS[id].unit, s.n, s.contracts, s.mean, s.median, s.p25, s.p75, s.min, s.max, s.iqr]);
      }
      downloadCSV('inframetrics_comparacion.csv', rows);
    }
  };
}

/* ------------------------------ AGRUPAR ------------------------------ */
const DIMS = [
  ['familia', 'Familia'], ['provincia', 'Provincia'], ['anio', 'Año'],
  ['unidad', 'Unidad'], ['concepto', 'Concepto'], ['categoria', 'Evidencia (E/D)'],
];
const METS = [
  ['n', 'n (observaciones)'], ['median', 'Mediana'], ['mean', 'Media'],
  ['p25', 'P25'], ['p75', 'P75'], ['p90', 'P90'], ['min', 'Mín'], ['max', 'Máx'], ['iqr', 'IQR'],
];
const PRESETS = [
  ['Observaciones por familia', { dim: 'familia', met: 'n' }],
  ['Mediana por provincia', { dim: 'provincia', met: 'median' }],
  ['Evolución por año', { dim: 'anio', met: 'median' }],
  ['Conceptos más observados', { dim: 'concepto', met: 'n' }],
  ['Mediana por unidad', { dim: 'unidad', met: 'median' }],
];

function agruparCompute(q) {
  const f = fDeQ(q);
  const dim = q.dim || 'familia';
  const met = q.met || 'n';
  const fam = q.fam || '', unit = q.unit || '';
  const groups = new Map();
  for (const o of D.obs) {
    if (f.cat !== 'all' && CATS[o[4]] !== f.cat) continue;
    if (f.prov >= 0 && o[2] !== f.prov) continue;
    const y = YEARS[o[3]];
    if (y < f.y0 || y > f.y1) continue;
    const it = ITEMS[o[0]];
    if (fam && it.fam !== fam) continue;
    if (unit && it.unit !== unit) continue;
    let k, label;
    if (dim === 'familia') { k = it.fam; label = it.fam; }
    else if (dim === 'provincia') { k = o[2]; label = D.provincias[o[2]][1]; }
    else if (dim === 'anio') { k = y; label = String(y); }
    else if (dim === 'unidad') { k = it.unit || '(sin unidad)'; label = it.unit || '(sin unidad)'; }
    else if (dim === 'categoria') { k = CATS[o[4]]; label = CATS[o[4]]; }
    else { k = o[0]; label = it.name; } // concepto
    let g = groups.get(k);
    if (!g) { g = { vals: [], cs: new Set(), label }; groups.set(k, g); }
    g.vals.push(o[1]); g.cs.add(o[5]);
  }
  const out = [];
  for (const [k, g] of groups) out.push({ k, label: g.label, st: statsOf(g.vals, g.cs.size) });
  const mv = (st) => met === 'n' ? st.n : st[met];
  out.sort((a, b) => (mv(b.st) || 0) - (mv(a.st) || 0));
  if (dim === 'familia') out.sort((a, b) => String(a.label).localeCompare(String(b.label), 'es'));
  return out;
}

function viewAgrupar(q) {
  const dim = q.dim || 'familia';
  const met = q.met || 'n';
  const f = fDeQ(q);
  const fam = q.fam || '', unit = q.unit || '';
  AG = { dim, met, q };
  const dimOpts = DIMS.map(([k, l]) => `<option value="${k}" ${k === dim ? 'selected' : ''}>${l}</option>`).join('');
  const metOpts = METS.map(([k, l]) => `<option value="${k}" ${k === met ? 'selected' : ''}>${l}</option>`).join('');
  const famOpts = '<option value="">Todas</option>' + D.familias.slice().sort((a, b) => a.localeCompare(b, 'es')).map((x) => `<option value="${esc(x)}" ${x === fam ? 'selected' : ''}>${esc(x)}</option>`).join('');
  const unitOpts = '<option value="">Todas</option>' + D.unidades.filter(Boolean).map((x) => `<option value="${esc(x)}" ${x === unit ? 'selected' : ''}>${esc(x)}</option>`).join('');

  const rows = agruparCompute(q);
  const totalObs = rows.reduce((a, r) => a + r.st.n, 0);
  const mv = (st) => met === 'n' ? st.n : st[met];
  const top = rows.slice(0, 24).map((r) => ({
    l: (r.label || '').length > 34 ? r.label.slice(0, 34) + '…' : r.label,
    v: mv(r.st), f: (v) => met === 'n' ? fmtInt(v) : fmtShort(v),
    t: r.label + ': n=' + r.st.n + ' · mediana ' + fmtN(r.st.median) + ' · media ' + fmtN(r.st.mean),
  }));
  const metLabel = (METS.find((m) => m[0] === met) || ['', met])[1];

  const presets = PRESETS.map(([t, p]) => {
    const nq = Object.assign({}, q, p);
    return `<a class="btn sm" href="${esc(buildHash('agrupar', nq))}">${esc(t)}</a>`;
  }).join('');

  return `
  <div class="card">
    <div class="filters">
      <label class="fld">Dimensión<select id="a-dim">${dimOpts}</select></label>
      <label class="fld">Métrica<select id="a-met">${metOpts}</select></label>
      <label class="fld">Familia<select id="a-fam">${famOpts}</select></label>
      <label class="fld">Unidad<select id="a-unit">${unitOpts}</select></label>
      <span style="flex:1"></span>
      <button class="btn sm" data-act="csv-ag">Descargar CSV</button>
    </div>
    ${filtrosHTML(q)}
    <div class="pill-row" style="margin-bottom:0">${presets}</div>
  </div>
  <div class="sec"><div class="h"><h3>${esc(metLabel)} por ${esc((DIMS.find((d) => d[0] === dim) || ['', dim])[1].toLowerCase())}</h3>
    <span class="s">${rows.length.toLocaleString('es-ES')} grupos · ${fmtInt(totalObs)} observaciones · evidencia ${esc(f.cat === 'all' ? 'E+D' : f.cat)} · ${f.y0}–${f.y1}${f.prov >= 0 ? ' · ' + esc(D.provincias[f.prov][1]) : ''}</span></div>
    <div class="card">${hbarsHTML(top)}</div>
  </div>
  <div class="sec"><div class="h"><h3>Tabla</h3><span class="s">ordenada por ${esc(metLabel.toLowerCase())} · top ${Math.min(rows.length, 400).toLocaleString('es-ES')} de ${rows.length.toLocaleString('es-ES')}</span></div>
    <div class="tbl-wrap" style="max-height:520px"><table class="tbl"><thead><tr>
      <th>${esc((DIMS.find((d) => d[0] === dim) || ['', dim])[1])}</th><th class="num">n</th><th class="num">Mediana</th><th class="num">Media</th>
      <th class="num">P25</th><th class="num">P75</th><th class="num">Mín</th><th class="num">Máx</th><th class="num">IQR</th>
    </tr></thead><tbody>
    ${rows.slice(0, 400).map((r) => `<tr title="${esc(r.label)}"><td>${esc((r.label || '').length > 90 ? r.label.slice(0, 90) + '…' : r.label)}</td>
      <td class="num">${fmtInt(r.st.n)}</td><td class="num"><b>${fmtN(r.st.median)}</b></td><td class="num">${fmtN(r.st.mean)}</td>
      <td class="num">${fmtN(r.st.p25)}</td><td class="num">${fmtN(r.st.p75)}</td><td class="num">${fmtN(r.st.min)}</td><td class="num">${fmtN(r.st.max)}</td><td class="num">${fmtN(r.st.iqr)}</td></tr>`).join('')}
    </tbody></table></div>
  </div>`;
}

function wireAgrupar(q) {
  const view = $('#view');
  // change de selects de agrupar (a-*)
  const prevChange = view.onchange;
  view.onchange = (e) => {
    const el = e.target;
    if (el.id && el.id.startsWith('a-')) {
      const cur = parseHash();
      const nq = Object.assign({}, cur.q);
      if (el.id === 'a-dim') nq.dim = el.value;
      if (el.id === 'a-met') nq.met = el.value;
      if (el.id === 'a-fam') nq.fam = el.value;
      if (el.id === 'a-unit') nq.unit = el.value;
      if (el.dataset && el.dataset.qk) nq[el.dataset.qk] = el.value;
      go('agrupar', nq);
      return;
    }
    if (prevChange) prevChange.call(view, e);
  };
  view.onclick = (e) => {
    const b = e.target.closest('[data-act="csv-ag"]');
    if (!b) return;
    const rows = agruparCompute(q);
    const dimLabel = (DIMS.find((d) => d[0] === AG.dim) || ['', AG.dim])[1];
    const out = [[dimLabel, 'n', 'mediana', 'media', 'p25', 'p75', 'min', 'max', 'iqr', 'contratos']];
    for (const r of rows) out.push([r.label, r.st.n, r.st.median, r.st.mean, r.st.p25, r.st.p75, r.st.min, r.st.max, r.st.iqr, r.st.contracts]);
    downloadCSV('inframetrics_agrupado_' + AG.dim + '_' + AG.met + '.csv', out);
  };
}

/* ------------------------------ EXPLORAR ------------------------------ */
let _unitStats = null;
function unitStats() {
  if (_unitStats) return _unitStats;
  const m = new Map();
  for (const it of ITEMS) {
    const u = it.unit || '';
    let o = m.get(u);
    if (!o) { o = { u, nItems: 0, nObs: 0, vals: [] }; m.set(u, o); }
    o.nItems++;
    for (const x of OBS[it.i]) { if (CATS[x[3]] !== 'E') continue; o.nObs++; o.vals.push(x[0]); }
  }
  _unitStats = [...m.values()].map((o) => ({ u: o.u, nItems: o.nItems, nObs: o.nObs, st: o.vals.length >= 3 ? statsOf(o.vals, null) : null }))
    .sort((a, b) => b.nObs - a.nObs);
  return _unitStats;
}
function viewExplorar() {
  const fams = [...AGG.famStats.entries()].map(([f, g]) => ({ f, ...g }))
    .sort((a, b) => a.f.localeCompare(b.f, 'es'));
  const rows = fams.map((x) => `<tr class="click" data-fam="${esc(x.f)}">
    <td><span class="tag">${esc(x.f)}</span></td>
    <td class="num">${fmtInt(x.nItems)}</td>
    <td class="num">${fmtInt(x.nObs)}</td>
    <td class="num"><b>${x.st ? fmtN(x.st.median) : '—'}</b></td>
    <td class="num">${x.st ? fmtN(x.st.mean) : '—'}</td>
    <td class="num">${x.st ? fmtN(x.st.p25) + ' – ' + fmtN(x.st.p75) : '—'}</td>
  </tr>`).join('');
  const byYear = AGG.byYear.filter((x) => x.k >= 2000 && x.k <= 2026).map((x) => ({ l: String(x.k), v: x.v }));
  const byUnit = AGG.byUnit.slice(0, 10).map((x) => ({ l: x.k || '(sin unidad)', v: x.v, f: fmtInt }));
  return `
  <div class="card"><h3>Familias del catálogo</h3>
    <div class="tbl-wrap" style="max-height:420px"><table class="tbl"><thead><tr>
      <th>Familia</th><th class="num">Conceptos</th><th class="num">Observaciones</th><th class="num">Mediana (E)</th><th class="num">Media</th><th class="num">P25 – P75</th>
    </tr></thead><tbody>${rows}</tbody></table></div>
    <p class="note" style="margin-top:6px">Haz clic en una familia para buscarla. La mediana combina conceptos de la familia (solo evidencia E); mezcla unidades, sirve para ver el orden de magnitud.</p>
  </div>
  <div class="grid2">
    <div class="card"><h3>Observaciones por año</h3>${vbarsHTML(byYear, { labels: true })}</div>
    <div class="card"><h3>Unidades más frecuentes</h3>${hbarsHTML(byUnit)}</div>
  </div>
  <div class="card"><h3>Por unidad de medida</h3>
    <div class="tbl-wrap"><table class="tbl"><thead><tr>
      <th>Unidad</th><th class="num">Conceptos</th><th class="num">Observaciones (E)</th><th class="num">Mediana</th><th class="num">P25 – P75</th>
    </tr></thead><tbody>${unitStats().map((x) => `<tr><td><b>${esc(x.u || '(sin unidad)')}</b></td>
      <td class="num">${fmtInt(x.nItems)}</td><td class="num">${fmtInt(x.nObs)}</td>
      <td class="num">${x.st ? fmtN(x.st.median) : '—'}</td>
      <td class="num">${x.st ? fmtN(x.st.p25) + ' – ' + fmtN(x.st.p75) : '—'}</td></tr>`).join('')}</tbody></table></div>
    <p class="note" style="margin-top:6px">Unidades normalizadas del catálogo (${unitStats().length}): las variantes del BC3 (m², M2, m▓) se agrupan en la misma unidad. La mediana mezcla conceptos distintos dentro de la unidad: sirve para comparar el orden de magnitud, no como precio de un concepto concreto.</p>
  </div>`;
}

/* ------------------------------ PERSONAL (mano de obra) ------------------------------ */
function viewPersonal(q) {
  if (!PERS) return '<div class="card"><p class="muted">Cargando precios de personal…</p></div>';
  const roles = PERS.roles || [];
  const rn = Object.fromEntries(roles.map((r) => [r.id, r.name]));
  if (!roles.length) return '<div class="card"><p class="muted">Sin datos de mano de obra en este snapshot.</p></div>';
  const CG = PERS.cargas || null;
  const escala = roles.map((r) => `<tr${r.id === 'otros' ? ' class="muted"' : ''}>
      <td><b>${esc(r.name)}</b></td>
      <td class="num"><b>${fmtN(r.med)}</b></td>
      <td class="num">${fmtN(r.p25)} – ${fmtN(r.p75)}</td>
      <td class="num" title="precio básico × ${CG ? CG.factor_indefinido : ''} (cuota empresa SS 2026, contrato indefinido)"><b>${r.med_ss != null ? fmtN(r.med_ss) : '—'}</b></td>
      <td class="num">${fmtN(r.mn)} – ${fmtN(r.mx)}</td>
      <td class="num">${fmtInt(r.n)}</td>
      <td class="num">${fmtInt(r.docs)}</td></tr>`).join('');
  const chart = roles.filter((r) => r.id !== 'otros').map((r) => ({
    l: r.name, v: r.med, f: (x) => fmtN(x) + ' €/h',
    t: r.name + ': mediana ' + fmtN(r.med) + ' €/h · P25–P75 ' + fmtN(r.p25) + '–' + fmtN(r.p75) + ' · n=' + r.n + ' · ' + r.docs + ' docs',
  }));
  const gres = (PERS.gremios || []).map((g) => `<tr><td>${esc(g.name)}</td><td class="num"><b>${fmtN(g.med)}</b></td><td class="num">${fmtN(g.p25)} – ${fmtN(g.p75)}</td><td class="num">${fmtInt(g.n)}</td></tr>`).join('');
  const tits = (PERS.titulos || []).slice(0, 150).map((t) => `<tr>
      <td>${esc(t[0])}</td>
      <td class="small">${esc(rn[t[1]] || t[1] || '—')}</td>
      <td class="small">${esc(t[2] || '—')}</td>
      <td class="num"><b>${fmtN(t[4])}</b></td>
      <td class="num">${fmtN(t[5])} – ${fmtN(t[6])}</td>
      <td class="num">${fmtInt(t[3])}</td></tr>`).join('');
  const nTit = (PERS.titulos || []).length;
  return `
  <div class="card">
    <h2 style="margin:0 0 4px">Precio de la hora de personal</h2>
    <p class="lead" style="margin:0">${fmtInt(PERS.n_lineas)} líneas de mano de obra de ${fmtInt(PERS.n_docs)} presupuestos BC3
      · años ${esc(PERS.anio_min || '')}–${esc(PERS.anio_max || '')} · precio básico €/h (sin Seguridad Social ni pluses)</p>
    <p class="small muted" style="margin:8px 0 0">La categoría sale del texto del concepto BC3 («OFICIAL 1ª FONTANERO»,
      «PEON ORDINARIO»…). Se conserva el título exacto en la tabla de detalle y en el
      <a href="https://github.com/Ntizar/InfraMetrics/blob/main/datos/mano_de_obra.csv" target="_blank" rel="noopener">CSV de mano de obra →</a></p>
  </div>
  <div class="sec"><div class="h"><h3>Escalafón: mediana €/h por categoría (peón → ingeniero)</h3>
    <span class="s">ordenado de peón a ingeniero, no por precio</span></div>
    <div class="card">
      <div class="tbl-wrap"><table class="tbl"><thead><tr>
        <th>Categoría</th><th class="num">Mediana €/h</th><th class="num">P25 – P75</th><th class="num">Con cuota empresa €/h</th><th class="num">Mín – Máx</th><th class="num">Líneas</th><th class="num">Documentos</th>
      </tr></thead><tbody>${escala}</tbody></table></div>
      <p class="note" style="margin-top:6px">Mediana del precio básico de mano de obra en €/h. «Cuadrilla» es el precio de un equipo completo (no comparable con una persona); «Sin clasificar» agrupa títulos no reconocidos (p. ej. «Medidas las horas trabajadas»).</p>
    </div>
  </div>
  ${CG ? `<div class="card"><h3>Seguridad Social y pluses (cuota empresa ${CG.anio})</h3>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Concepto (cuota a cargo de la empresa)</th><th class="num">% sobre base</th></tr></thead>
    <tbody>${CG.conceptos.map((c) => `<tr${c[0].includes('temporal') ? ' class="muted"' : ''}><td>${esc(c[0])}</td><td class="num">${fmtN(c[1])} %</td></tr>`).join('')}
      <tr><td><b>Total contrato indefinido</b> (lo usado en la columna «Con cuota empresa»)</td><td class="num"><b>${fmtN(CG.total_indefinido)} % → ×${fmtN(CG.factor_indefinido)}</b></td></tr>
      <tr class="muted"><td>Total contrato temporal</td><td class="num">${fmtN(CG.total_temporal)} % → ×${fmtN(CG.factor_temporal)}</td></tr>
    </tbody></table></div>
    <p class="note" style="margin-top:6px"><b>Fuente:</b> ${esc(CG.fuente)}. <b>Pluses:</b> ${esc(CG.pluses)}. <b>Aviso:</b> ${esc(CG.aviso)} (cada composición BC3 puede traer su propio coeficiente).</p>
  </div>` : ''}
  <div class="card"><h3>Mediana €/h por categoría</h3>${hbarsHTML(chart)}</div>
  <div class="card"><h3>Por gremio</h3>
    <div class="tbl-wrap"><table class="tbl"><thead><tr>
      <th>Gremio (según el título)</th><th class="num">Mediana €/h</th><th class="num">P25 – P75</th><th class="num">Líneas</th>
    </tr></thead><tbody>${gres}</tbody></table></div>
    <p class="note" style="margin-top:6px">Solo se asigna gremio cuando el título lo nombra (p. ej. «Oficial 1ª electricista»); los títulos genéricos («Oficial 1ª construcción») van a «Construcción / Obra civil».</p>
  </div>
  <div class="card"><h3>Títulos más frecuentes <span class="muted" style="font-weight:400;font-size:11.5px">· ${fmtInt(nTit)} títulos distintos en total; se muestran los 150 con más líneas</span></h3>
    <div class="tbl-wrap" style="max-height:520px"><table class="tbl"><thead><tr>
      <th>Título del BC3</th><th>Categoría</th><th>Gremio</th><th class="num">Mediana</th><th class="num">P25 – P75</th><th class="num">n</th>
    </tr></thead><tbody>${tits}</tbody></table></div>
  </div>`;
}

/* ------------------------------ PROYECTOS ------------------------------ */
let PJ = { q: '', sort: 'nObs', dir: 'desc' };

function viewProyectos() {
  PJ = { q: '', sort: 'nObs', dir: 'desc' };
  return `
  <div class="searchbox"><span class="mg">⌕</span>
    <input id="p-flt" placeholder="Filtrar expedientes por título, provincia o estado…" autocomplete="off"></div>
  <div id="proj-res"></div>
  <p class="note" style="margin-top:8px">Los ${D.contratos.length} expedientes con presupuesto BC3 extraído. n = observaciones de precio; coef. = adjudicación / presupuesto de licitación.</p>`;
}

function renderProyectosTable() {
  const el = $('#proj-res');
  if (!el) return;
  const q = norm(PJ.q || '');
  let rows = CONTRACTS.filter((c) => {
    if (!q) return true;
    const hay = norm((c.title || '') + ' ' + (D.provincias[c.provIdx] ? D.provincias[c.provIdx][1] : '') + ' ' + c.status);
    return q.split(/\s+/).every((t) => hay.includes(t));
  });
  const val = (c) => PJ.sort === 'title' ? c.title : PJ.sort === 'prov' ? D.provincias[c.provIdx][1] : PJ.sort === 'date' ? c.date : (c[PJ.sort] == null ? -Infinity : c[PJ.sort]);
  rows = rows.slice().sort((a, b) => {
    const va = val(a), vb = val(b);
    const d = typeof va === 'string' ? va.localeCompare(vb, 'es') : va - vb;
    return PJ.dir === 'asc' ? d : -d;
  });
  const th = (k, l, num) => {
    const on = PJ.sort === k;
    return `<th data-psort="${k}" class="${num ? 'num' : ''} ${on ? 'sorted' : ''}">${l}${on ? (PJ.dir === 'asc' ? ' ▲' : ' ▼') : ''}</th>`;
  };
  el.innerHTML = `<div class="tbl-wrap"><table class="tbl"><thead><tr>
    ${th('title', 'Expediente')}${th('prov', 'Provincia')}${th('budget', 'Presupuesto', 1)}${th('award', 'Adjudicación', 1)}${th('coef', 'Coef.', 1)}${th('date', 'Fecha', 1)}${th('nObs', 'n', 1)}
  </tr></thead><tbody>` + rows.map((c) => {
    const coef = c.budget > 0 && c.award != null ? c.award / c.budget : null;
    return `<tr>
      <td><div class="nm">${c.url ? `<a href="${esc(c.url)}" target="_blank" rel="noopener" style="color:inherit">${esc(c.title.length > 110 ? c.title.slice(0, 110) + '…' : c.title)}</a>` : esc(c.title.length > 110 ? c.title.slice(0, 110) + '…' : c.title)}</div><div class="cd">${esc(c.id)} · ${esc(c.status)}${c.url ? ' · <a href="' + esc(c.url) + '" target="_blank" rel="noopener" style="color:var(--acc)">ver ficha ↗</a>' : ''}</div></td>
      <td><span class="tag">${esc(D.provincias[c.provIdx] ? D.provincias[c.provIdx][1] : '—')}</span></td>
      <td class="num">${c.budget != null ? fmtInt(c.budget) + ' €' : '—'}</td>
      <td class="num">${c.award != null ? fmtInt(c.award) + ' €' : '—'}</td>
      <td class="num">${coef != null ? coef.toLocaleString('es-ES', { maximumFractionDigits: 3 }) : '—'}</td>
      <td class="num">${esc(c.date || '—')}</td>
      <td class="num">${fmtInt(c.nObs)}</td></tr>`;
  }).join('') + '</tbody></table></div>';
}

function wireProyectos() {
  renderProyectosTable();
  const view = $('#view');
  view.onclick = (e) => {
    const th = e.target.closest('th[data-psort]');
    if (!th) return;
    const k = th.dataset.psort;
    if (PJ.sort === k) PJ.dir = PJ.dir === 'desc' ? 'asc' : 'desc';
    else { PJ.sort = k; PJ.dir = (k === 'title' || k === 'prov') ? 'asc' : 'desc'; }
    renderProyectosTable();
  };
}

/* ------------------------------ METODOLOGÍA ------------------------------ */
function viewMetodologia() {
  const R = D.resumen;
  const cats = (D.metodologia && D.metodologia.evidencias) || [];
  const repo = 'https://github.com/Ntizar/InfraMetrics';
  return `
  <div class="card">
    <h2>Qué es InfraMetrics</h2>
    <p>Observatorio de <b>precios reales de ingeniería y construcción</b> extraídos de documentación pública de
    licitaciones (PLACSP, Plataforma de Contratación del Sector Público). Cada observación es una partida de un
    presupuesto de proyecto (fichero BC3) con su precio unitario, su unidad, su año, su provincia y el documento
    que la acredita.</p>
    <p class="muted">Pipeline: Fuente → Expediente → Proyecto → Documento → Extracción (BC3) → Normalización →
    Estadística → API/MCP → Visor. Nivel 0: determinista, sin IA.</p>
  </div>

  <div class="grid2">
    <div class="card"><h3>Categorías de evidencia</h3>
      <table class="tbl"><thead><tr><th>Cat.</th><th>Significado</th><th class="num">n</th></tr></thead><tbody>
      ${cats.map((c) => `<tr><td><b>${esc(c.cat)}</b></td><td>${esc(c.significado)}</td><td class="num">${c.n != null ? fmtInt(c.n) : '—'}</td></tr>`).join('')}
      </tbody></table>
      <p class="note" style="margin-top:8px">A/B/C todavía sin datos; D no es una observación de mérito (se usa como estimación). E es precio de proyecto de licitación.</p>
    </div>
    <div class="card"><h3>Calidad y umbrales</h3>
      <dl class="kv">
        <dt>Observaciones</dt><dd>${fmtInt(R.obs_total)}</dd>
        <dt>· E (proyecto)</dt><dd>${fmtInt(R.obs_e)}</dd>
        <dt>· D (estimado)</dt><dd>${fmtInt(R.obs_d)}</dd>
        <dt>Documentos</dt><dd>${fmtInt(R.docs_total)} (${fmtInt(R.docs_ok)} con texto ok)</dd>
        <dt>Expedientes</dt><dd>${fmtInt(R.contratos)} · ${fmtInt(R.adjudicados)} adjudicados</dd>
        <dt>Expedientes con precios</dt><dd>${fmtInt(R.contratos_con_precios)}</dd>
        <dt>Conceptos</dt><dd>${fmtInt(R.items)} (${fmtInt(D.calidad ? D.calidad.items_baja_confianza : 0)} con confianza baja)</dd>
        <dt>Estadísticas</dt><dd>${fmtInt(R.stats)}</dd>
        <dt>Evidencias</dt><dd>${fmtInt(R.evidencias)}</dd>
      </dl>
      <p class="note" style="margin-top:8px">Umbrales de publicación: n ≥ 3 observaciones y ≥ 2 contratos por concepto (ámbito nacional, evidencia E).</p>
    </div>
  </div>

  <div class="card" style="margin-top:12px">
    <h3>Limitaciones</h3>
    <ul class="small" style="margin:0;padding-left:18px;color:var(--dim);line-height:1.7">
      <li>Solo se cubre lo que se puede extraer de BC3: ${fmtInt(R.contratos_con_precios)} expedientes de ${fmtInt(R.contratos)} tienen observaciones.</li>
      <li>Los precios son de proyecto/licitación (E), no de obra certificada. D se reconstruye por baja global y no es observado.</li>
      <li>No hay series por empresa ni indicadores €/km, €/m², €/hab.</li>
      <li>El catálogo mezcla niveles: la familia «varios» agrupa conceptos con nombre libre (baja confianza).</li>
      <li>Provincia es el lugar de ejecución cuando la ficha lo trae; ${fmtInt(D.obs.filter((o) => o[2] === 0).length)} observaciones no tienen provincia.</li>
      <li>Trazabilidad: cada observación enlaza a la ficha del expediente en PLACSP (deeplink) y al documento BC3 original del que sale; el fragmento literal de la línea está en <code>datos/evidencias.csv</code>.</li>
      <li>La serie anual mezcla precios de conceptos distintos: úsala para ver volumen, no nivel.</li>
    </ul>
  </div>

  <div class="card" style="margin-top:12px">
    <h3>Datos y reproducción</h3>
    <div class="pill-row">
      <a class="btn" href="${repo}" target="_blank" rel="noopener">Repositorio GitHub</a>
      <a class="btn" href="${repo}/tree/main/datos" target="_blank" rel="noopener">CSV completos (datos/)</a>
      <a class="btn" href="${repo}/blob/main/docs/METHODOLOGY.md" target="_blank" rel="noopener">METHODOLOGY.md</a>
      <a class="btn" href="${repo}/blob/main/docs/LIMITACIONES.md" target="_blank" rel="noopener">LIMITACIONES.md</a>
      <a class="btn" href="visor.json" target="_blank" rel="noopener">visor.json</a>
    </div>
    <p class="note">Snapshot: ${esc(D.generado || '')} · los datos se regeneran con <code>scripts/export_visor.py</code> y <code>scripts/export_csv.py</code>.
    Los CSV de <code>datos/</code>: observaciones, evidencias, estadísticas, expedientes, contratos_raw, documentos, partidas_crudas, conceptos, mediciones, proyectos, adjudicaciones, calidad_checks.</p>
  </div>`;
}

/* ------------------------------ arranque ------------------------------ */
function init() {
  const saved = localStorage.getItem('im-theme');
  if (saved === 'light') document.body.classList.add('light');

  fetch('visor.json')
    .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then((d) => {
      D = d;
      prep();
      BU.p = String(D.provincias.findIndex(p => p[0] === (proyecto.provincia ?? '28')));
      BU.y = proyecto.anio || '';
      window.addEventListener('hashchange', render);
      render();
      const btn = $('#theme');
      btn.onclick = () => {
        document.body.classList.toggle('light');
        localStorage.setItem('im-theme', document.body.classList.contains('light') ? 'light' : 'dark');
      };
    })
    .catch((err) => {
      $('#view').innerHTML = `<div class="err"><b>No se pudo cargar visor.json.</b> ${esc(err.message)}<br>
        Si estás abriendo el HTML desde el disco, sirve la carpeta con un servidor: <code>python3 -m http.server</code>.<br>
        En github.io funciona directamente.</div>`;
    });
}
init();
