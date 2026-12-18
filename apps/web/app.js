/* InfraMetrics · utilidades de cliente (sin dependencias). */
(function () {
  const NAV = [
    ["index.html", "Inicio"],
    ["buscar.html", "Buscador"],
    ["proyectos.html", "Proyectos"],
    ["/visor/#/presupuesto", "Presupuestar"],
    ["auditor.html", "Auditor"],
    ["calidad.html", "Calidad"],
    ["metodologia.html", "Metodología"],
    ["api.html", "API y MCP"],
  ];
  const CCAA = {
    "01": "Andalucía", "02": "Aragón", "03": "Asturias", "04": "Illes Balears", "05": "Canarias",
    "06": "Cantabria", "07": "Castilla y León", "08": "Castilla-La Mancha", "09": "Cataluña",
    "10": "Comunitat Valenciana", "11": "Extremadura", "12": "Galicia", "13": "Comunidad de Madrid",
    "14": "Región de Murcia", "15": "Navarra", "16": "País Vasco", "17": "La Rioja",
    "18": "Ceuta", "19": "Melilla",
  };
  const EV = {
    A: "Certificado / liquidado",
    B: "Contractual u ofertado",
    C: "Reconstruido con coeficiente acreditado",
    D: "Estimado (baja global no acreditada)",
    E: "Proyecto / referencia presupuestaria",
  };
  const PT = {
    project_unit_price: "Precio de proyecto",
    contractual_reconstructed: "Contractual reconstruido",
    contractual_unit_price: "Contractual",
    offered_unit_price: "Ofertado",
    certified_unit_price: "Certificado",
    settled_unit_price: "Liquidado",
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
  async function api(path, opts) {
    const r = await fetch(path, opts);
    let body = null;
    try { body = await r.json(); } catch (e) { /* sin JSON */ }
    if (!r.ok) {
      const msg = (body && (body.detail || body.error?.message)) || ("HTTP " + r.status);
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return body;
  }
  const eur = (n, d = 2) => n == null ? "—" :
    Number(n).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d }) + " €";
  const num = (n, d = 1) => n == null ? "—" :
    Number(n).toLocaleString("es-ES", { maximumFractionDigits: d });
  const pct = (n, d = 1) => n == null ? "—" :
    (n > 0 ? "+" : "") + Number(n).toFixed(d).replace(".", ",") + " %";
  const qp = (k) => new URLSearchParams(location.search).get(k);
  const ccaa = (c) => CCAA[String(c || "").padStart(2, "0")] || c || "—";
  const fecha = (s) => s ? String(s).slice(0, 10) : "—";

  function cabecera(activo) {
    const el = document.getElementById("cab");
    if (!el) return;
    const aqui = activo || location.pathname.split("/").pop() || "index.html";
    el.className = "nz-cab";
    el.innerHTML = '<a class="nz-cab__marca" href="index.html" style="text-decoration:none;color:inherit">InfraMetrics</a>' +
      '<nav class="nz-cab__nav">' + NAV.map(([h, t]) =>
        `<a href="${h}"${h === aqui ? ' aria-current="page"' : ""}>${t}</a>`).join("") + "</nav>";
  }
  function pie() {
    const el = document.getElementById("pie");
    if (!el) return;
    el.className = "im-pie";
    el.innerHTML = "<span>Datos públicos de contratación (PLACSP) · licencia y condiciones en <a class=\"nz-enlace\" href=\"metodologia.html\">metodología</a></span>" +
      "<span>Hecho con ❤️ por David Antizar</span>";
  }
  function cat(c) {
    return `<span class="im-tag im-cat-${esc(c)}" title="${esc(EV[c] || "")}">${esc(c || "—")}</span>`;
  }
  function tipo(t) { return PT[t] || t || "—"; }
  function init(activo) { cabecera(activo); pie(); }
  function error(caja, e) {
    if (caja) caja.innerHTML = `<div class="nz-aviso nz-aviso--error">${esc(e.message || e)}</div>`;
  }
  window.IM = { api, esc, eur, num, pct, qp, ccaa, fecha, cat, tipo, init, error, CCAA, EV, PT };
})();
