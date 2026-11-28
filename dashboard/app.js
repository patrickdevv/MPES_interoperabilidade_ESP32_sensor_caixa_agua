// Dashboard das caixas d'água: lê o Firebase em tempo real e manda comandos às placas.
// O visual dos cartões é o do dashboard do servidor local; os dados vêm do Realtime Database.
import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import {
  getAuth, onAuthStateChanged, signInWithEmailAndPassword, signOut, sendPasswordResetEmail, connectAuthEmulator,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";
import {
  getDatabase, ref, onValue, query, orderByChild, startAt, limitToLast, push, serverTimestamp, connectDatabaseEmulator,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-database.js";
import { firebaseConfig } from "./config.js";

const app = initializeApp(firebaseConfig);
const auth = getAuth(app);
const db = getDatabase(app);

// Aberto no próprio computador (localhost), o dashboard usa só o emulador do Firebase, com dados
// simulados (firebase/emulador.py). O endereço publicado nunca é localhost, então só vê o banco real.
const LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
if (LOCAL) {
  connectAuthEmulator(auth, "http://127.0.0.1:9099", { disableWarnings: true });
  connectDatabaseEmulator(db, "127.0.0.1", 9000);
  document.getElementById("seloLocal").hidden = false;
}

const OFFLINE_MS = 15000; // três envios de 5 s perdidos
const PERIODOS = { "15min": 15 * 60e3, "1h": 60 * 60e3, "24h": 24 * 60 * 60e3 };
const CORES = ["#4fc3f7", "#a78bfa", "#34d399", "#f5c542", "#f472b6", "#fb923c", "#22d3ee", "#c084fc"];
const $ = (id) => document.getElementById(id);

const caixas = new Map(); // torre -> { id, el, cor, latest, status, config, historico, eventos, comandos, estado, parar[] }
let periodo = "15min";
let desvio = 0; // relógio do servidor menos o relógio deste computador
let pararAcesso = null;
let somLigado = false, audio = null;

const agora = () => Date.now() + desvio;
const fmtHora = (ms) => new Date(ms).toLocaleTimeString("pt-BR");
const online = (c) => c.status?.vistoPorUltimo && agora() - c.status.vistoPorUltimo < OFFLINE_MS;

onValue(ref(db, ".info/serverTimeOffset"), (s) => { desvio = s.val() || 0; });

// ------------------------------------------------------------ login
onAuthStateChanged(auth, (usuario) => {
  $("telaLogin").hidden = !!usuario;
  $("telaApp").hidden = !usuario;
  if (usuario) {
    $("usuario").textContent = usuario.email;
    iniciar();
  } else {
    encerrar();
  }
});

$("formLogin").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("erroLogin").textContent = "";
  try {
    await signInWithEmailAndPassword(auth, $("email").value.trim(), $("senha").value);
  } catch (erro) {
    $("erroLogin").textContent = {
      "auth/too-many-requests": "Muitas tentativas. Espere um pouco e tente de novo.",
      "auth/network-request-failed": "Sem conexão com a internet. Confira a rede e tente de novo.",
      "auth/user-disabled": "Esta conta foi desativada.",
      "auth/invalid-email": "Esse e-mail não parece válido.",
    }[erro.code] || "E-mail ou senha incorretos.";
  }
});

$("esqueci").addEventListener("click", async () => {
  const email = $("email").value.trim();
  if (!email) { $("erroLogin").textContent = "Escreva o seu e-mail primeiro."; return; }
  try { await sendPasswordResetEmail(auth, email); } catch { /* não revela se a conta existe */ }
  $("erroLogin").textContent = "Se a conta existir, o e-mail para redefinir a senha chega em instantes.";
});

$("sair").addEventListener("click", () => signOut(auth));

// ------------------------------------------------------------ assinaturas do banco
function iniciar() {
  // as torres vêm do mapa de acesso: cada conta de placa tem a sua torre
  pararAcesso = onValue(ref(db, "acesso/placas"), (s) => {
    const torres = [...new Set(Object.values(s.val() || {}))].sort();
    for (const t of torres) if (!caixas.has(t)) assinarTorre(t);
    for (const [t, c] of caixas) if (!torres.includes(t)) removerTorre(t, c);
    $("nenhuma").hidden = caixas.size > 0;
    atualizarSeletor();
    atualizarLegenda();
  }, () => {
    $("nenhuma").hidden = false;
    $("nenhuma").textContent = "Esta conta não é de administradora, e por isso não vê as caixas.";
  });
}

function encerrar() {
  if (pararAcesso) pararAcesso();
  pararAcesso = null;
  for (const [t, c] of caixas) removerTorre(t, c);
  for (const id of ["eventos", "comandos", "cmdTorre", "legenda", "avisoCmd", "gNivel", "gTemp", "gUmid"]) $(id).innerHTML = "";
  $("eventos").innerHTML = '<li class="vazio">Nenhum evento registrado.</li>';
  $("nenhuma").textContent = "Aguardando a primeira leitura de alguma placa…";
  $("cmdMensagem").value = "";
  $("cmdLimite").value = "";
  atualizarStatus();
}

function assinarTorre(t) {
  const c = criarCartao(t);
  const base = `devices/${t}`;
  c.parar.push(onValue(ref(db, `${base}/latest`), (s) => { c.latest = s.val(); aplicarLeitura(c, true); atualizarStatus(); atualizarBotaoBomba(); }));
  c.parar.push(onValue(ref(db, `${base}/status`), (s) => { c.status = s.val(); atualizarStatus(); }));
  c.parar.push(onValue(ref(db, `${base}/config`), (s) => { c.config = s.val(); aplicarLeitura(c, false); }));
  c.parar.push(onValue(query(ref(db, `${base}/events`), orderByChild("ts"), limitToLast(30)), (s) => {
    c.eventos = [];
    s.forEach((f) => { c.eventos.push({ id: f.key, torre: t, ...f.val() }); });
    desenharEventos();
  }));
  c.parar.push(onValue(query(ref(db, `${base}/commands`), orderByChild("criadoEm"), limitToLast(8)), (s) => {
    c.comandos = [];
    s.forEach((f) => { c.comandos.push({ id: f.key, ...f.val() }); });
    desenharComandos();
  }));
  assinarHistorico(c);
}

function assinarHistorico(c) {
  if (c.pararHistorico) c.pararHistorico();
  // só o período escolhido: o histórico inteiro nunca desce para o navegador
  const consulta = query(ref(db, `devices/${c.id}/history`), orderByChild("ts"), startAt(agora() - PERIODOS[periodo]));
  c.pararHistorico = onValue(consulta, (s) => {
    c.historico = [];
    s.forEach((f) => { c.historico.push(f.val()); });
    desenharGraficos();
  });
}

function removerTorre(t, c) {
  c.parar.forEach((p) => p());
  if (c.pararHistorico) c.pararHistorico();
  c.el.remove();
  caixas.delete(t);
}

// ------------------------------------------------------------ som
function bipes() {
  if (!somLigado) return;
  audio = audio || new (window.AudioContext || window.webkitAudioContext)();
  const t0 = audio.currentTime + 0.05;
  for (let i = 0; i < 3; i++) {
    const o = audio.createOscillator(), g = audio.createGain(), t = t0 + i * 0.3;
    o.type = "square"; o.frequency.value = 2000;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.15, t + 0.01);
    g.gain.setValueAtTime(0.15, t + 0.15);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.17);
    o.connect(g).connect(audio.destination);
    o.start(t); o.stop(t + 0.2);
  }
}
$("som").addEventListener("click", (e) => {
  somLigado = !somLigado;
  e.currentTarget.setAttribute("aria-pressed", somLigado);
  e.currentTarget.textContent = somLigado ? "🔊 Som do alarme" : "🔈 Som do alarme";
  if (somLigado) { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); audio.resume(); }
});

// ------------------------------------------------------------ cartões
function criarCartao(t) {
  const el = $("tplCaixa").content.firstElementChild.cloneNode(true);
  const cor = CORES[caixas.size % CORES.length];
  el.style.setProperty("--cor", cor);
  el.querySelector(".id").textContent = t;
  el.dataset.id = t;
  const bolhas = el.querySelector(".bolhas");
  for (let i = 0; i < 10; i++) {
    const b = document.createElement("span"), s = 4 + Math.random() * 7;
    b.style.cssText = `left:${5 + Math.random() * 90}%;width:${s}px;height:${s}px;` +
      `animation-duration:${3 + Math.random() * 4}s;animation-delay:${-Math.random() * 6}s`;
    bolhas.appendChild(b);
  }
  const c = { id: t, el, cor, latest: null, status: null, config: null, historico: [], eventos: [], comandos: [], estado: null, parar: [] };
  caixas.set(t, c);
  const lista = $("caixas");
  const depois = [...lista.querySelectorAll(".caixa")].find((x) => x.dataset.id > t);
  lista.insertBefore(el, depois || null);
  return c;
}

function limiteDe(c) {
  return Number(c.latest?.limite ?? c.config?.limite ?? 25);
}

function estadoDe(c, nivel, limite) {
  const e = String(c.latest?.estado || "").toLowerCase();
  if (e.startsWith("crit") || e === "alarme") return "critico";
  if (e.startsWith("alert") || e === "atencao") return "alerta";
  if (e === "normal") return "normal";
  return nivel <= limite ? "critico" : nivel <= limite + 25 ? "alerta" : "normal";
}

function aplicarAmbiente(el, l) {
  const t = l.temperatura, u = l.umidade, lp = l.luz;
  const mt = el.querySelector(".med.temp"), ml = el.querySelector(".med.luz");
  if (t === null || t === undefined) {
    mt.className = "med temp vazia";
    mt.querySelector(".v").textContent = "—";
    mt.querySelector(".l").textContent = "sem sensor";
  } else {
    const faixaT = t < 18 ? "frio" : t < 28 ? "ameno" : t < 35 ? "quente" : "muitoquente";
    mt.className = "med temp " + faixaT;
    mt.querySelector(".v").innerHTML = Number(t).toFixed(1).replace(".", ",") + "<small>°C</small>";
    mt.querySelector(".l").textContent = u === null || u === undefined ? "temperatura" : `umidade ${Math.round(u)}%`;
  }
  if (lp === null || lp === undefined) {
    ml.className = "med luz vazia";
    ml.querySelector(".v").textContent = "—";
    ml.querySelector(".l").textContent = "sem sensor";
    ml.querySelector(".barra i").style.width = "0";
  } else {
    const p = Math.max(0, Math.min(100, Math.round(lp)));
    ml.className = "med luz";
    ml.querySelector(".v").innerHTML = p + "<small>%</small>";
    ml.querySelector(".l").textContent = l.tampaAberta ? "tampa aberta" : p < 35 ? "tampa fechada" : "luz na caixa";
    ml.querySelector(".barra i").style.width = p + "%";
  }
}

function aplicarLeitura(c, animar) {
  const l = c.latest;
  if (!l) return;
  const el = c.el;
  const nivel = Math.max(0, Math.min(100, Math.round(Number(l.nivel) || 0)));
  const limite = limiteDe(c);
  aplicarAmbiente(el, l);
  el.style.setProperty("--nivel", nivel);
  el.querySelector(".pct").textContent = nivel + "%";
  const acesos = Math.max(1, Math.ceil(nivel / 25));
  el.querySelectorAll(".bargraph b").forEach((b, i) => b.classList.toggle("aceso", i < acesos));
  // as marcas do tanque seguem o limite configurado
  const atencao = Math.min(100, limite + 25);
  el.querySelector(".marcas .m25").style.bottom = limite + "%";
  el.querySelector(".marcas .m50").style.bottom = atencao + "%";
  const c25 = el.querySelector(".escala .c25"), c50 = el.querySelector(".escala .c50");
  c25.style.bottom = limite + "%"; c25.textContent = limite + "%";
  c50.style.bottom = atencao + "%"; c50.textContent = atencao + "%";

  const estado = estadoDe(c, nivel, limite);
  const sit = el.querySelector(".situacao"), rot = el.querySelector(".rotulo"), btxt = el.querySelector(".btxt");
  if (estado === "critico") {
    sit.textContent = "CRÍTICO"; sit.className = "situacao critica"; rot.textContent = "nível crítico";
    btxt.textContent = `NÍVEL CRÍTICO, limite de ${limite}%`;
  } else if (estado === "alerta") {
    sit.textContent = "ALERTA"; sit.className = "situacao emalerta"; rot.textContent = "nível de alerta";
    btxt.textContent = `NÍVEL DE ALERTA, até ${atencao}%`;
  } else {
    sit.textContent = "Normal"; sit.className = "situacao ok"; rot.textContent = "nível da água";
  }
  if (estado !== "normal" && c.estado !== null && estado !== c.estado && animar && online(c)) {
    const tq = el.querySelector(".tanque");
    tq.classList.remove("tremer"); void tq.offsetWidth; tq.classList.add("tremer");
    if (estado === "critico") bipes();
  }
  c.estado = estado;
}

function atualizarStatus() {
  let on = 0, crit = 0, alrt = 0;
  for (const c of caixas.values()) {
    const ok = online(c);
    const pill = c.el.querySelector(".topo .pill");
    c.el.classList.toggle("offline", !ok);
    c.el.classList.toggle("critico", ok && c.estado === "critico");
    c.el.classList.toggle("alerta", ok && c.estado === "alerta");
    pill.className = "pill " + (!ok ? "" : c.estado === "critico" ? "crit" : c.estado === "alerta" ? "alrt" : "on");
    c.el.querySelector(".stxt").textContent = !ok ? "Offline" : c.estado === "critico" ? "Crítico" : c.estado === "alerta" ? "Alerta" : "Online";
    const visto = c.status?.vistoPorUltimo;
    if (visto) {
      const s = Math.max(0, Math.round((agora() - visto) / 1000));
      c.el.querySelector(".visto").textContent = "último dado há " + (s < 60 ? s + " s" : s < 3600 ? Math.round(s / 60) + " min" : Math.round(s / 3600) + " h");
      c.el.querySelector(".vtxt").textContent = "Último dado às " + fmtHora(visto) + ".";
    } else {
      c.el.querySelector(".visto").textContent = "ainda sem dados";
    }
    if (ok) on++;
    if (ok && c.estado === "critico") crit++;
    if (ok && c.estado === "alerta") alrt++;
  }
  const n = caixas.size;
  $("pTotal").lastElementChild.textContent = n + (n === 1 ? " caixa" : " caixas");
  $("pOnline").className = "pill" + (on ? " on" : "");
  $("pOnline").lastElementChild.textContent = on + " online";
  $("pCrit").hidden = !crit;
  $("pCrit").className = "pill crit";
  $("pCrit").lastElementChild.textContent = crit + (crit === 1 ? " crítica" : " críticas");
  $("pAlrt").hidden = !alrt;
  $("pAlrt").lastElementChild.textContent = alrt + " em alerta";
  document.body.classList.toggle("critico", crit > 0);
  document.body.classList.toggle("alerta", alrt > 0);
  const avisos = [];
  if (crit) avisos.push(`${crit} crítica${crit > 1 ? "s" : ""}`);
  if (alrt) avisos.push(`${alrt} em alerta`);
  document.title = (avisos.length ? "⚠ " + avisos.join(", ") + " · " : "") + "Caixas d'Água do Condomínio";
}

// ------------------------------------------------------------ gráficos
function atualizarLegenda() {
  const leg = $("legenda");
  leg.innerHTML = "";
  for (const c of [...caixas.values()].sort((a, b) => a.id.localeCompare(b.id))) {
    const s = document.createElement("span");
    s.innerHTML = "<i></i>";
    s.firstChild.style.background = c.cor;
    s.append(c.id);
    leg.appendChild(s);
  }
}

function desenharGrafico(svgId, campo, fixo) {
  const svg = $(svgId);
  const W = svg.clientWidth || 360, H = svg.clientHeight || 130, pad = 6;
  const fim = agora(), ini = fim - PERIODOS[periodo];
  const pontos = [];
  for (const c of caixas.values()) for (const p of c.historico) {
    if (p.ts >= ini && p[campo] !== undefined && p[campo] !== null) pontos.push(Number(p[campo]));
  }
  let [min, max] = fixo || [Math.min(...pontos, Infinity), Math.max(...pontos, -Infinity)];
  if (!fixo) {
    if (!pontos.length) { min = 0; max = 1; }
    const folga = Math.max(1, (max - min) * 0.15);
    min -= folga; max += folga;
  }
  const x = (t) => pad + ((t - ini) / (fim - ini)) * (W - 2 * pad);
  const y = (v) => pad + (1 - (v - min) / (max - min)) * (H - 2 * pad);
  let html = "";
  for (const v of fixo ? [25, 50, 75] : [min + (max - min) / 2]) {
    html += `<line x1="0" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="rgba(255,255,255,.08)" stroke-dasharray="4 4"/>`;
    html += `<text x="4" y="${y(v) - 4}" font-size="10" fill="#8aa6bf">${Math.round(v * 10) / 10}</text>`;
  }
  for (const c of caixas.values()) {
    if (campo === "nivel") {
      const lim = limiteDe(c);
      html += `<line x1="0" x2="${W}" y1="${y(lim)}" y2="${y(lim)}" stroke="${c.cor}" stroke-opacity=".5" stroke-dasharray="2 5"/>`;
    }
    const serie = c.historico.filter((p) => p.ts >= ini && p[campo] !== undefined && p[campo] !== null);
    if (!serie.length) continue;
    const d = serie.map((p, i) => `${i ? "L" : "M"}${x(p.ts).toFixed(1)} ${y(Number(p[campo])).toFixed(1)}`).join(" ");
    html += `<path d="${d}" fill="none" stroke="${c.cor}" stroke-width="2" stroke-linejoin="round"/>`;
    const u = serie[serie.length - 1];
    html += `<circle cx="${x(u.ts)}" cy="${y(Number(u[campo]))}" r="3" fill="${c.cor}"/>`;
  }
  if (!pontos.length) html += `<text x="${W / 2}" y="${H / 2}" text-anchor="middle" font-size="12" fill="#8aa6bf">sem dados no período</text>`;
  svg.innerHTML = html;
  return ini;
}

function desenharGraficos() {
  const ini = desenharGrafico("gNivel", "nivel", [0, 100]);
  desenharGrafico("gTemp", "temperatura");
  desenharGrafico("gUmid", "umidade", [0, 100]);
  const desde = "desde " + fmtHora(ini).slice(0, 5);
  $("iniNivel").textContent = $("iniTemp").textContent = $("iniUmid").textContent = desde;
}

document.querySelectorAll("[data-periodo]").forEach((b) => b.addEventListener("click", () => {
  periodo = b.dataset.periodo;
  document.querySelectorAll("[data-periodo]").forEach((x) => x.classList.toggle("ativo", x === b));
  for (const c of caixas.values()) assinarHistorico(c);
}));

$("csv").addEventListener("click", () => {
  const c = caixas.get($("cmdTorre").value);
  if (!c) return;
  const ini = agora() - PERIODOS[periodo];
  const campos = ["nivel", "temperatura", "umidade", "luz", "som", "vibracao"];
  const linhas = [["data_hora", ...campos].join(";")];
  for (const p of c.historico.filter((h) => h.ts >= ini)) {
    linhas.push([new Date(p.ts).toLocaleString("pt-BR"), ...campos.map((k) => p[k] ?? "")].join(";"));
  }
  const blob = new Blob(["﻿" + linhas.join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `historico-${c.id}-${periodo}.csv`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
});

// ------------------------------------------------------------ eventos
const TEXTOS = {
  nivel_critico: ["atingiu o nível crítico", "critico"], critico_inicio: ["atingiu o nível crítico", "critico"],
  nivel_alerta: ["entrou em alerta", "alerta"], alerta_inicio: ["entrou em alerta", "alerta"],
  normalizado: ["voltou ao normal", "ok"], critico_fim: ["saiu do nível crítico", "ok"],
  tampa_aberta: ["tampa aberta", "critico"], vazamento: ["possível vazamento (umidade alta)", "critico"],
  bomba_ligada: ["bomba ligou", "info"], bomba_desligada: ["bomba desligou", "info"],
  vibracao: ["vibração forte", "alerta"], ruido: ["ruído alto", "alerta"],
  limite: ["limite alterado", "info"], mensagem: ["mensagem exibida", "info"],
};

function desenharEventos() {
  const todos = [...caixas.values()].flatMap((c) => c.eventos).sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 40);
  const ul = $("eventos");
  ul.innerHTML = "";
  if (!todos.length) { ul.innerHTML = '<li class="vazio">Nenhum evento registrado.</li>'; return; }
  for (const ev of todos) {
    const [texto, sev] = TEXTOS[ev.tipo] || [String(ev.tipo).replaceAll("_", " "), "info"];
    const li = document.createElement("li");
    li.className = "sev-" + sev;
    li.innerHTML = `<span class="ic"></span><div><div><strong></strong> <span class="t"></span></div><time></time> <span class="rec"></span></div>`;
    li.querySelector("strong").textContent = ev.torre;
    li.querySelector(".t").textContent = texto + (ev.valor !== undefined && ev.valor !== null ? ` (${ev.valor})` : "");
    li.querySelector("time").textContent = ev.ts ? new Date(ev.ts).toLocaleString("pt-BR") : "";
    if (ev.reconhecido) li.querySelector(".rec").textContent = "reconhecido" + (ev.reconhecidoEm ? " às " + fmtHora(ev.reconhecidoEm) : "");
    ul.appendChild(li);
  }
}

// ------------------------------------------------------------ comandos
function atualizarSeletor() {
  const sel = $("cmdTorre"), atual = sel.value;
  sel.innerHTML = "";
  for (const t of [...caixas.keys()].sort()) {
    const o = document.createElement("option");
    o.value = o.textContent = t;
    sel.appendChild(o);
  }
  if (caixas.has(atual)) sel.value = atual;
  desenharComandos();
}
$("cmdTorre").addEventListener("change", desenharComandos);

async function enviarComando(tipo, valor) {
  const t = $("cmdTorre").value;
  if (!t) return false;
  $("avisoCmd").textContent = "Enviando…";
  try {
    await push(ref(db, `devices/${t}/commands`), {
      tipo, valor, criadoEm: serverTimestamp(), criadoPor: auth.currentUser.email, estado: "pendente",
    });
    $("avisoCmd").textContent = `Comando enviado para ${t}. Aguardando a placa confirmar.`;
    return true;
  } catch {
    $("avisoCmd").textContent = "O banco recusou o comando. Confira o valor e se a sua conta é de administradora.";
    return false;
  }
}

$("fLimite").addEventListener("submit", (e) => {
  e.preventDefault();
  const v = Number($("cmdLimite").value);
  if (!(v >= 10 && v <= 60)) { $("avisoCmd").textContent = "O limite vai de 10 a 60%."; return; }
  enviarComando("limite", v);
});
$("fMensagem").addEventListener("submit", (e) => {
  e.preventDefault();
  const m = $("cmdMensagem").value.trim().slice(0, 40);
  if (m) { enviarComando("mensagem", m); $("cmdMensagem").value = ""; }
});
$("cmdReconhecer").addEventListener("click", () => enviarComando("reconhecer", true));
function atualizarBotaoBomba() {
  const c = caixas.get($("cmdTorre").value), b = $("cmdBomba");
  const ligada = !!c?.latest?.bombaLigada;
  b.disabled = !c;
  b.dataset.ligar = String(!ligada);
  b.textContent = ligada ? "Desligar bomba" : "Ligar bomba";
}
$("cmdBomba").addEventListener("click", (e) => {
  enviarComando("bomba", e.currentTarget.dataset.ligar === "true");
});

const NOMES = { limite: "limite", mensagem: "mensagem", reconhecer: "reconhecer alarme", bomba: "bomba" };

function desenharComandos() {
  atualizarBotaoBomba();
  const c = caixas.get($("cmdTorre").value);
  const ul = $("comandos");
  ul.innerHTML = "";
  if (!c) return;
  for (const cmd of [...c.comandos].reverse()) {
    const li = document.createElement("li");
    li.innerHTML = '<span class="o"></span><span class="est"></span>';
    let valor = cmd.valor;
    if (cmd.tipo === "limite") valor = valor + "%";
    if (cmd.tipo === "bomba") valor = valor ? "ligar" : "desligar";
    if (cmd.tipo === "reconhecer") valor = "";
    li.querySelector(".o").textContent = `${cmd.criadoEm ? fmtHora(cmd.criadoEm) : ""} ${NOMES[cmd.tipo] || cmd.tipo} ${valor}`.trim();
    const est = li.querySelector(".est");
    est.className = "est " + cmd.estado;
    est.textContent = cmd.estado === "executado"
      ? "✓ executado" + (cmd.executadoEm ? " às " + fmtHora(cmd.executadoEm) : "")
      : cmd.estado === "vencido" ? "vencido" : "pendente";
    ul.appendChild(li);
  }
}

setInterval(() => { atualizarStatus(); desenharGraficos(); }, 1000);
// reassinar o histórico a cada 5 min evita acumular o dia inteiro com a página aberta no filtro de 15 min
setInterval(() => { for (const c of caixas.values()) assinarHistorico(c); }, 5 * 60e3);
window.addEventListener("resize", desenharGraficos);
