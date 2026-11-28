// Peças visuais da Nível: o logo, a caixa d'água desenhada, os ícones, o gráfico e os formatos de texto.

export const nomeTorre = (id) => String(id).split("-")
  .map((p) => (p.length === 1 ? p.toUpperCase() : p[0].toUpperCase() + p.slice(1))).join(" ");
export const hora = (ms) => new Date(ms).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
export const horaSeg = (ms) => new Date(ms).toLocaleTimeString("pt-BR");
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const num = (v, casas = 0) => (v == null || Number.isNaN(Number(v)) ? "--" : Number(v).toFixed(casas).replace(".", ","));

export function relativo(ms) {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 5) return "agora";
  if (s < 60) return `há ${s} s`;
  if (s < 3600) return `há ${Math.round(s / 60)} min`;
  return `há ${Math.round(s / 3600)} h`;
}

let seq = 0;
const novoId = (prefixo) => `${prefixo}-${++seq}`;

// ------------------------------------------------------------ o logo: a gota com a água até a metade
const GOTA = "M20 6.5C20 6.5 30.5 18 30.5 24.6A10.5 10.5 0 0 1 9.5 24.6C9.5 18 20 6.5 20 6.5Z";
export function logo(tam = 34, escuro = false) {
  const id = novoId("gota");
  return `<svg width="${tam}" height="${tam}" viewBox="0 0 40 40" aria-hidden="true">` +
    `<defs><clipPath id="${id}"><path d="${GOTA}"/></clipPath></defs>` +
    `<rect width="40" height="40" rx="11" fill="${escuro ? "#1F3350" : "#0C1A2B"}"/>` +
    `<path d="${GOTA}" fill="#FFFFFF"/>` +
    `<path clip-path="url(#${id})" d="M4 23.5Q7.75 20.5 11.5 23.5T19 23.5T26.5 23.5T34 23.5T41.5 23.5V40H4Z" fill="#3D7BFF"/></svg>`;
}

// ------------------------------------------------------------ a caixa d'água, em corte, com a água em onda
export const CORES = {
  normal: ["#3D7BFF", "#9DBDFF"], alerta: ["#F5A524", "#FFD58A"],
  critico: ["#E5484D", "#F6A9AB"], offline: ["#A3B1C3", "#D3DAE4"],
};
const CORPO = "M40 70 H180 L169 196 Q168 208 156 208 H64 Q52 208 51 196 Z";
const yDe = (pct) => 208 - Math.max(0, Math.min(100, pct)) * 1.38; // o corpo vai de y=70 (100%) a y=208 (0%)

export function caixa(rotulo, regua = true) {
  const id = novoId("corpo");
  const marcas = !regua ? "" : [0, 25, 50, 75, 100].map((p) =>
    `<line x1="30" x2="37" y1="${yDe(p)}" y2="${yDe(p)}" stroke="#A3B1C3" stroke-width="1.5"/>` +
    `<text x="27" y="${yDe(p) + 3.5}" text-anchor="end" font-size="10" font-family="Inter, sans-serif" fill="#6B7A90">${p}</text>`).join("");
  return `<svg class="caixa-svg" viewBox="0 0 240 230" role="img" aria-label="${esc(rotulo)}">
    <defs><clipPath id="${id}"><path d="${CORPO}"/></clipPath></defs>
    <ellipse cx="110" cy="217" rx="76" ry="6" fill="#0C1A2B" opacity="0.08"/>
    <path d="M180 96 H204 V52" stroke="#9AAEC6" stroke-width="7" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
    <rect x="164" y="186" width="30" height="10" rx="3" fill="#9AAEC6"/><rect x="190" y="183" width="8" height="16" rx="2" fill="#7E93AD"/>
    <path d="${CORPO}" fill="#EEF3FA"/>
    <g clip-path="url(#${id})"><g class="agua" style="transform: translateY(${yDe(0) - 9}px)">
      <g class="mar tras"><path class="onda-tras" d="M0 8 Q25 0 50 8 T100 8 T150 8 T200 8 T250 8 T300 8 T350 8 T400 8 V230 H0Z" fill="${CORES.normal[1]}"/></g>
      <g class="mar"><path class="onda-frente" d="M0 11 Q25 19 50 11 T100 11 T150 11 T200 11 T250 11 T300 11 T350 11 T400 11 V230 H0Z" fill="${CORES.normal[0]}"/></g>
    </g></g>
    <path d="M42.4 104 H177.6 M45.2 139 H174.8 M48.1 173 H171.9" stroke="#0C1A2B" stroke-opacity="0.09" stroke-width="2" fill="none"/>
    <line class="limite" x1="44" x2="176" y1="${yDe(25)}" y2="${yDe(25)}" stroke="#0C1A2B" stroke-width="1.6" stroke-dasharray="5 5" opacity="0.55"/>
    <path d="${CORPO}" fill="none" stroke="#2B4A70" stroke-width="3" stroke-linejoin="round"/>
    <path d="M34 70 Q110 30 186 70 Z" fill="#2F6FD6"/>
    <path d="M52 62 Q110 40 168 62" stroke="#FFFFFF" stroke-opacity="0.35" stroke-width="3" fill="none" stroke-linecap="round"/>
    <rect x="30" y="64" width="160" height="12" rx="6" fill="#2457B8"/><rect x="96" y="40" width="28" height="11" rx="4" fill="#2457B8"/>
    ${regua ? `<g aria-hidden="true">${marcas}</g><text class="limite-t" x="186" y="${yDe(25) + 4}" font-size="11" font-weight="700" font-family="Inter, sans-serif" fill="#44546A">mín 25%</text>` : ""}
  </svg>`;
}

// muda só o que mudou: a água sobe ou desce com transição e a onda não reinicia
export function atualizarCaixa(svg, nivel, limite, estado, rotulo) {
  const [forte, clara] = CORES[estado] || CORES.normal;
  svg.querySelector(".agua").style.transform = `translateY(${yDe(nivel) - 9}px)`;
  svg.querySelector(".onda-frente").setAttribute("fill", forte);
  svg.querySelector(".onda-tras").setAttribute("fill", clara);
  const lin = svg.querySelector(".limite");
  lin.setAttribute("y1", yDe(limite)); lin.setAttribute("y2", yDe(limite));
  const t = svg.querySelector(".limite-t");
  if (t) { t.setAttribute("y", yDe(limite) + 4); t.textContent = `mín ${limite}%`; }
  svg.setAttribute("aria-label", rotulo);
}

// ------------------------------------------------------------ ícones
const P = {
  alerta: '<path d="M12 3 2 20h20L12 3z"/><path d="M12 10v4M12 17h.01"/>',
  ok: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  sino: '<path d="M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15L6 16z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
  enviar: '<path d="M4 12l16-8-6 16-2.5-6.5L4 12z"/>',
  baixar: '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
};
export const icone = (nome, tam = 18) =>
  `<svg class="ic" width="${tam}" height="${tam}" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${P[nome]}</svg>`;

// ------------------------------------------------------------ o gráfico do histórico
// curva monótona (Fritsch-Carlson): suave, sem passar dos pontos nem voltar no tempo
function suave(p) {
  const n = p.length;
  if (n < 3) return p.map((q, i) => `${i ? "L" : "M"}${q[0]},${q[1]}`).join(" ");
  const dx = [], m = [];
  for (let i = 0; i < n - 1; i++) { dx[i] = p[i + 1][0] - p[i][0]; m[i] = (p[i + 1][1] - p[i][1]) / dx[i]; }
  const t = [m[0]];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2;
  t[n - 1] = m[n - 2];
  for (let i = 0; i < n - 1; i++) {
    if (m[i] === 0) { t[i] = t[i + 1] = 0; continue; }
    const a = t[i] / m[i], b = t[i + 1] / m[i], s = a * a + b * b;
    if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m[i]; t[i + 1] = k * b * m[i]; }
  }
  let d = `M${p[0][0]},${p[0][1]}`;
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3;
    d += ` C${p[i][0] + h},${p[i][1] + t[i] * h} ${p[i + 1][0] - h},${p[i + 1][1] - t[i + 1] * h} ${p[i + 1][0]},${p[i + 1][1]}`;
  }
  return d;
}

// separa a série onde a placa ficou sem mandar dados, para não inventar uma reta no buraco
function trechos(pontos, buraco) {
  const r = [];
  let atual = [];
  for (const q of pontos) {
    if (atual.length && q.t - atual[atual.length - 1].t > buraco) { r.push(atual); atual = []; }
    if (!atual.length || q.t > atual[atual.length - 1].t) atual.push(q);
  }
  if (atual.length) r.push(atual);
  return r;
}

// series: [{nome, cor, pontos: [{t, v}], limite?}]; op: {ini, fim, min?, max?, unidade, casas}
export function desenharGrafico(svg, dica, series, op) {
  const W = svg.clientWidth || 1200, H = svg.clientHeight || 300;
  const m = { e: 44, d: 12, c: 14, b: 26 };
  const vistas = series.map((s) => ({ ...s, pontos: s.pontos.filter((q) => q.t >= op.ini).sort((a, b) => a.t - b.t) }));
  const valores = vistas.flatMap((s) => s.pontos.map((q) => q.v));
  let { min, max } = op;
  if (min === undefined) {
    min = valores.length ? Math.min(...valores) : 0; max = valores.length ? Math.max(...valores) : 1;
    const folga = Math.max(0.5, (max - min) * 0.25);
    min = Math.floor(min - folga); max = Math.ceil(max + folga);
  }
  const x = (t) => m.e + ((t - op.ini) / (op.fim - op.ini)) * (W - m.e - m.d);
  const y = (v) => m.c + (1 - (v - min) / (max - min)) * (H - m.c - m.b);
  const fmt = (v) => num(v, op.casas);
  let html = "";
  for (let i = 0; i <= 4; i++) {
    const v = min + ((max - min) * i) / 4;
    html += `<line class="grade-l" x1="${m.e}" x2="${W - m.d}" y1="${y(v)}" y2="${y(v)}"/>` +
      `<text class="eixo" x="${m.e - 10}" y="${y(v) + 4}" text-anchor="end">${fmt(v)}</text>`;
  }
  for (let i = 0; i <= 4; i++) {
    const t = op.ini + ((op.fim - op.ini) * i) / 4;
    html += `<text class="eixo" x="${x(t)}" y="${H - 6}" text-anchor="${i === 0 ? "start" : i === 4 ? "end" : "middle"}">${i === 4 ? "agora" : hora(t)}</text>`;
  }
  for (const s of vistas) {
    if (s.limite !== undefined) html += `<line x1="${m.e}" x2="${W - m.d}" y1="${y(s.limite)}" y2="${y(s.limite)}" stroke="${s.cor}" stroke-opacity=".5" stroke-dasharray="6 6"/>`;
  }
  const buraco = Math.max(120e3, (op.fim - op.ini) / 20);
  for (const s of vistas) {
    for (const tr of trechos(s.pontos, buraco)) {
      html += `<path d="${suave(tr.map((q) => [x(q.t), y(q.v)]))}" fill="none" stroke="${s.cor}" stroke-width="3" stroke-linecap="round"/>`;
    }
    const u = s.pontos[s.pontos.length - 1];
    if (u) html += `<circle cx="${x(u.t)}" cy="${y(u.v)}" r="5" fill="#FFFFFF" stroke="${s.cor}" stroke-width="2.5"/>`;
  }
  if (!valores.length) html += `<text class="vazio-t" x="${W / 2}" y="${H / 2}" text-anchor="middle">Sem leituras neste período</text>`;
  html += `<line class="mira" y1="${m.c}" y2="${H - m.b}" visibility="hidden"/>`;
  svg.innerHTML = html;

  svg.onpointermove = (e) => {
    if (!valores.length) return;
    const r = svg.getBoundingClientRect();
    const t = op.ini + ((e.clientX - r.left - m.e) / (W - m.e - m.d)) * (op.fim - op.ini);
    const linhas = [];
    for (const s of vistas) {
      if (!s.pontos.length) continue;
      const q = s.pontos.reduce((a, b) => (Math.abs(b.t - t) < Math.abs(a.t - t) ? b : a));
      if (Math.abs(q.t - t) <= buraco / 2) linhas.push(`<span><i style="background:${s.cor}"></i>${esc(s.nome)}<b>${fmt(q.v)}${op.unidade}</b></span>`);
    }
    const mira = svg.querySelector(".mira");
    if (!linhas.length) { mira.setAttribute("visibility", "hidden"); dica.hidden = true; return; }
    mira.setAttribute("x1", x(t)); mira.setAttribute("x2", x(t)); mira.setAttribute("visibility", "visible");
    dica.hidden = false;
    dica.innerHTML = `<time>${horaSeg(t)}</time>${linhas.join("")}`;
    dica.style.left = `${Math.min(W - 160, Math.max(0, x(t) + 12))}px`;
    dica.style.top = "8px";
  };
  svg.onpointerleave = () => { dica.hidden = true; svg.querySelector(".mira")?.setAttribute("visibility", "hidden"); };
}
