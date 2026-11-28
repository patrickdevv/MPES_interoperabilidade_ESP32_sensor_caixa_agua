// Nível: o sistema web das caixas d'água. Lê o Firebase em tempo real e manda comandos às placas.
// Rotas: #/ capa (pública), #/entrar login, #/painel e #/dados (só com login).
import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import {
  getAuth, onAuthStateChanged, signInWithEmailAndPassword, signOut, sendPasswordResetEmail, connectAuthEmulator,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";
import {
  getDatabase, ref, onValue, query, orderByChild, startAt, limitToLast, push, serverTimestamp, connectDatabaseEmulator,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-database.js";
import { firebaseConfig } from "./config.js";
import { nomeTorre, icone } from "./visual.js";
import { pintarMarcas, vitrine, painel, dados, invalidarGrafico, COR_TORRE } from "./telas.js";

const app = initializeApp(firebaseConfig);
const auth = getAuth(app);
const db = getDatabase(app);
const $ = (id) => document.getElementById(id);

// Aberto no próprio computador (localhost), o sistema usa só o emulador do Firebase, com dados
// simulados (firebase/emulador.py). O endereço publicado nunca é localhost, então só vê o banco real.
const LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
if (LOCAL) {
  connectAuthEmulator(auth, "http://127.0.0.1:9099", { disableWarnings: true });
  connectDatabaseEmulator(db, "127.0.0.1", 9000);
  $("seloLocal").hidden = false;
  $("seloLocalLogin").hidden = false;
}

const OFFLINE_MS = 15000; // três envios de 5 s perdidos
const PERIODOS = { "15min": 15 * 60e3, "1h": 60 * 60e3, "24h": 24 * 60 * 60e3 };
const caixas = new Map(); // torre -> { id, cor, latest, status, config, historico, eventos, comandos, estado, el, parar[] }
const st = { alvo: null, filtro: "todas", metrica: "nivel", periodo: "1h", desvio: 0, som: false, usuario: null };
let pararAcesso = null, quadro = 0, audio = null;

const agora = () => Date.now() + st.desvio;
const online = (c) => !!c.status?.vistoPorUltimo && agora() - c.status.vistoPorUltimo < OFFLINE_MS;
const limiteDe = (c) => Number(c.latest?.limite ?? c.config?.limite ?? 25);
const nivelDe = (c) => Math.max(0, Math.min(100, Math.round(Number(c.latest?.nivel) || 0)));
function estadoDe(c) {
  const e = String(c.latest?.estado || "").toLowerCase(), n = nivelDe(c), lim = limiteDe(c);
  if (e.startsWith("crit") || e === "alarme") return "critico";
  if (e.startsWith("alert") || e === "atencao") return "alerta";
  if (e === "normal") return "normal";
  return n <= lim ? "critico" : n <= lim + 25 ? "alerta" : "normal";
}
const ctx = { online, limiteDe, nivelDe, agora, get alvo() { return st.alvo; }, get periodoMs() { return PERIODOS[st.periodo]; } };

onValue(ref(db, ".info/serverTimeOffset"), (s) => { st.desvio = s.val() || 0; });
pintarMarcas();
vitrine();
$("som").innerHTML = icone("sino");
$("enviarMsg").innerHTML = icone("enviar");

// ------------------------------------------------------------ rotas
function rota() {
  const r = location.hash.replace(/^#\/?/, "");
  const logado = !!st.usuario;
  if ((r === "painel" || r === "dados") && !logado) { location.replace("#/entrar"); return; }
  if (r === "entrar" && logado) { location.replace("#/painel"); return; }
  const tela = r === "entrar" ? "login" : r === "painel" || r === "dados" ? "app" : "capa";
  $("telaCapa").hidden = tela !== "capa";
  $("telaLogin").hidden = tela !== "login";
  $("telaApp").hidden = tela !== "app";
  $("vistaPainel").hidden = r !== "painel";
  $("vistaDados").hidden = r !== "dados";
  $("abaPainel").toggleAttribute("aria-current", r === "painel");
  $("abaDados").toggleAttribute("aria-current", r === "dados");
  if (r === "painel") $("abaPainel").setAttribute("aria-current", "page");
  if (r === "dados") $("abaDados").setAttribute("aria-current", "page");
  // links da capa para as seções (#historia, #como) não são rotas: ficam na capa e rolam até lá
  if (tela === "capa" && r && !["", "/"].includes(r)) document.getElementById(r)?.scrollIntoView();
  document.title = { capa: "Nível · controle completo da água do condomínio", login: "Entrar · Nível",
    app: (r === "dados" ? "Dados" : "Painel") + " · Nível" }[tela];
  invalidarGrafico();
  agendar();
}
addEventListener("hashchange", rota);

// ------------------------------------------------------------ login
onAuthStateChanged(auth, (u) => {
  st.usuario = u;
  if (u) {
    $("avatar").textContent = (u.email || "?")[0].toUpperCase();
    $("nomeUsuario").textContent = (u.email || "").split("@")[0];
    iniciar();
  } else encerrar();
  rota();
});
$("formLogin").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("erroLogin").textContent = "";
  try {
    await signInWithEmailAndPassword(auth, $("email").value.trim(), $("senha").value);
    location.hash = "#/painel";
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
  $("erroLogin").textContent = "Se a conta existir, o e-mail para trocar a senha chega em instantes.";
});
$("sair").addEventListener("click", async () => { await signOut(auth); location.hash = "#/"; });

// ------------------------------------------------------------ assinaturas do banco
function iniciar() {
  if (pararAcesso) return;
  pararAcesso = onValue(ref(db, "acesso/placas"), (s) => {
    const torres = [...new Set(Object.values(s.val() || {}))].sort();
    for (const t of torres) if (!caixas.has(t)) assinar(t);
    for (const [t, c] of caixas) if (!torres.includes(t)) remover(t, c);
    if (!caixas.has(st.alvo)) st.alvo = torres[0] || null;
    agendar();
  }, () => { $("frase").textContent = "Esta conta não é de administradora, e por isso não vê as caixas."; });
}
function encerrar() {
  if (pararAcesso) pararAcesso();
  pararAcesso = null;
  for (const [t, c] of caixas) remover(t, c);
  st.alvo = null;
  for (const id of ["kpis", "alvo", "comandos", "filtroTorres", "resumo", "legenda", "tabela", "eventos", "grafico", "alertaAtivo"]) $(id).innerHTML = "";
  $("frase").textContent = "Carregando as caixas…";
  $("mensagem").value = "";
  invalidarGrafico();
}
function assinar(t) {
  const c = { id: t, cor: COR_TORRE[caixas.size % COR_TORRE.length], latest: null, status: null, config: null,
    historico: [], eventos: [], comandos: [], estado: null, parar: [] };
  caixas.set(t, c);
  const b = `devices/${t}`;
  const lista = (snap) => { const r = []; snap.forEach((f) => { r.push({ id: f.key, torre: t, ...f.val() }); }); return r; };
  c.parar.push(onValue(ref(db, `${b}/latest`), (s) => { c.latest = s.val(); agendar(); }));
  c.parar.push(onValue(ref(db, `${b}/status`), (s) => { c.status = s.val(); agendar(); }));
  c.parar.push(onValue(ref(db, `${b}/config`), (s) => { c.config = s.val(); agendar(); }));
  c.parar.push(onValue(query(ref(db, `${b}/events`), orderByChild("ts"), limitToLast(40)), (s) => { c.eventos = lista(s); agendar(); }));
  c.parar.push(onValue(query(ref(db, `${b}/commands`), orderByChild("criadoEm"), limitToLast(8)), (s) => { c.comandos = lista(s); agendar(); }));
  assinarHistorico(c);
}
function assinarHistorico(c) {
  if (c.pararHist) c.pararHist();
  // só o período escolhido desce para o navegador
  const q = query(ref(db, `devices/${c.id}/history`), orderByChild("ts"), startAt(agora() - PERIODOS[st.periodo]));
  c.pararHist = onValue(q, (s) => { c.historico = []; s.forEach((f) => { c.historico.push(f.val()); }); agendar(); });
}
function remover(t, c) {
  c.parar.forEach((p) => p());
  if (c.pararHist) c.pararHist();
  c.el?.remove();
  caixas.delete(t);
}

// ------------------------------------------------------------ desenho
function agendar() { if (!quadro) quadro = requestAnimationFrame(() => { quadro = 0; desenhar(); }); }
function desenhar() {
  if (!st.usuario) return;
  const lista = [...caixas.values()];
  let on = 0;
  for (const c of lista) {
    const antes = c.estado;
    c.estado = estadoDe(c);
    if (online(c)) { on++; if (c.estado === "critico" && antes && antes !== "critico") bipes(); }
  }
  const chip = $("chipOnline");
  chip.className = "chip " + (on ? "normal" : "offline");
  chip.lastElementChild.textContent = `${on} de ${lista.length} online`;
  const h = new Date().getHours();
  $("saudacao").textContent = `${h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite"}, ${$("nomeUsuario").textContent}`;
  if (!$("vistaPainel").hidden) painel(lista, ctx);
  if (!$("vistaDados").hidden) dados(lista, ctx, st);
}

// ------------------------------------------------------------ comandos
function aviso(texto) {
  const t = $("toast");
  t.textContent = texto; t.hidden = false;
  clearTimeout(aviso.t); aviso.t = setTimeout(() => { t.hidden = true; }, 3500);
}
async function enviarComando(torre, tipo, valor) {
  if (!torre) return false;
  try {
    await push(ref(db, `devices/${torre}/commands`), { tipo, valor, criadoEm: serverTimestamp(), criadoPor: st.usuario.email, estado: "pendente" });
    aviso(`Enviado para a ${nomeTorre(torre)}. Aguardando a placa confirmar.`);
    return true;
  } catch {
    aviso("O banco recusou o comando. Confira se a sua conta é de administradora.");
    return false;
  }
}
$("alvo").addEventListener("click", (e) => {
  const b = e.target.closest("[data-torre]");
  if (!b) return;
  st.alvo = b.dataset.torre;
  delete $("limite").dataset.mexido;
  delete $("chBomba").dataset.enviando;
  agendar();
});
$("limite").addEventListener("input", (e) => { e.target.dataset.mexido = "1"; $("limiteSaida").textContent = e.target.value + "%"; });
$("fLimite").addEventListener("submit", (e) => {
  e.preventDefault();
  enviarComando(st.alvo, "limite", Number($("limite").value));
  delete $("limite").dataset.mexido;
});
$("fMensagem").addEventListener("submit", (e) => {
  e.preventDefault();
  const m = $("mensagem").value.trim().slice(0, 40);
  if (m) { enviarComando(st.alvo, "mensagem", m); $("mensagem").value = ""; }
});
$("chBomba").addEventListener("click", async (e) => {
  const chave = e.currentTarget, torre = st.alvo, ligar = chave.getAttribute("aria-pressed") !== "true";
  chave.dataset.enviando = torre;
  chave.setAttribute("aria-pressed", String(ligar));
  if (!(await enviarComando(torre, "bomba", ligar))) { chave.setAttribute("aria-pressed", String(!ligar)); delete chave.dataset.enviando; return; }
  // até a placa confirmar, a chave mostra o pedido; depois volta a seguir o estado real da bomba
  setTimeout(() => { if (chave.dataset.enviando === torre) delete chave.dataset.enviando; agendar(); }, 8000);
});
$("alertaAtivo").addEventListener("click", (e) => {
  const b = e.target.closest("[data-reconhecer]");
  if (b) enviarComando(b.dataset.reconhecer, "reconhecer", true);
});

// ------------------------------------------------------------ dados: filtros e CSV
$("filtroTorres").addEventListener("click", (e) => {
  const b = e.target.closest("[data-filtro]");
  if (b) { st.filtro = b.dataset.filtro; invalidarGrafico(); agendar(); }
});
document.querySelectorAll("[data-metrica]").forEach((b) => b.addEventListener("click", () => {
  st.metrica = b.dataset.metrica;
  document.querySelectorAll("[data-metrica]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  invalidarGrafico(); agendar();
}));
document.querySelectorAll("[data-periodo]").forEach((b) => b.addEventListener("click", () => {
  st.periodo = b.dataset.periodo;
  document.querySelectorAll("[data-periodo]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  for (const c of caixas.values()) assinarHistorico(c);
  invalidarGrafico();
}));
$("csv").addEventListener("click", () => {
  const ini = agora() - PERIODOS[st.periodo];
  const campos = ["nivel", "temperatura", "umidade", "luz", "som", "vibracao"];
  const linhas = [["torre", "data_hora", ...campos].join(";")];
  for (const c of caixas.values()) {
    if (st.filtro !== "todas" && c.id !== st.filtro) continue;
    for (const p of c.historico.filter((h) => h.ts >= ini)) linhas.push([c.id, new Date(p.ts).toLocaleString("pt-BR"), ...campos.map((k) => p[k] ?? "")].join(";"));
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["﻿" + linhas.join("\n")], { type: "text/csv;charset=utf-8" }));
  a.download = `nivel-historico-${st.periodo}.csv`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
});

// ------------------------------------------------------------ som do alarme
function bipes() {
  if (!st.som) return;
  audio = audio || new (window.AudioContext || window.webkitAudioContext)();
  const t0 = audio.currentTime + 0.05;
  for (let i = 0; i < 3; i++) {
    const o = audio.createOscillator(), g = audio.createGain(), t = t0 + i * 0.3;
    o.type = "sine"; o.frequency.value = 1400;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(0.2, t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.2);
    o.connect(g).connect(audio.destination);
    o.start(t); o.stop(t + 0.22);
  }
}
$("som").addEventListener("click", (e) => {
  st.som = !st.som;
  e.currentTarget.setAttribute("aria-pressed", String(st.som));
  if (st.som) { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); audio.resume(); }
  aviso(st.som ? "Som do alarme ligado." : "Som do alarme desligado.");
});

setInterval(agendar, 1000);
// reassinar o histórico a cada 5 min evita acumular o dia inteiro com a página aberta
setInterval(() => { for (const c of caixas.values()) assinarHistorico(c); }, 5 * 60e3);
addEventListener("resize", () => { invalidarGrafico(); agendar(); });
rota();
