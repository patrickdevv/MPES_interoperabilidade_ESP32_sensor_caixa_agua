// Nível: o sistema web das caixas d'água. Rotas: #/ capa (pública), #/entrar login, #/painel, #/dados e #/diagnostico (só com login).
// A capa abre leve: o Firebase (banco.js) e as telas do sistema (telas.js) só são baixados quando precisam.
import { logo, caixa, atualizarCaixa, icone, nomeTorre } from "./visual.js";

const $ = (id) => document.getElementById(id);
const raiz = document.documentElement;
const LOCAL = ["localhost", "127.0.0.1"].includes(location.hostname);
const PERIODOS = { "15min": 15 * 60e3, "1h": 60 * 60e3, "24h": 24 * 60 * 60e3 };
const semMovimento = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
// usuario: undefined enquanto não se sabe se há sessão, null sem login
const st = { usuario: undefined, alvo: null, filtro: "todas", metrica: "nivel", periodo: "1h", som: false, tela: null, vista: null, semAcesso: false, diagTorre: null, diagMetrica: "idfBloco" };
let banco = null, carregandoBanco = null, telas = null, carregandoTelas = null, quadro = 0, audio = null;

if (LOCAL) { $("seloLocal").hidden = false; $("seloLocalLogin").hidden = false; }

// ------------------------------------------------------------ o que a capa mostra de cara
document.querySelectorAll("[data-logo]").forEach((el) => {
  el.insertAdjacentHTML("afterbegin", logo(el.dataset.logo === "escuro" ? 32 : 34, el.dataset.logo === "escuro"));
});
function vitrine() {
  // as caixas da capa são um exemplo fixo: a página pública não lê o banco
  const ex = [["Torre A", 12, "critico", "Crítico"], ["Torre B", 70, "normal", "Normal"], ["Torre C", 41, "alerta", "Atenção"]];
  $("vitrine").innerHTML = ex.map(([n, v, e, r]) => `<div><b>${n}</b>${caixa(`${n} com ${v}%`, false)}<strong>${v}%</strong><span class="chip ${e}">${r}</span></div>`).join("");
  [...$("vitrine").querySelectorAll("svg")].forEach((s, i) => atualizarCaixa(s, ex[i][1], 25, ex[i][2], `${ex[i][0]} com ${ex[i][1]}%`));
  const mini = [["A", 12, "critico"], ["B", 70, "normal"], ["C", 41, "alerta"], ["D", 86, "normal"], ["E", 63, "normal"]];
  $("barrasLogin").innerHTML = mini.map(([n]) => `<div>${caixa(`Torre ${n}`, false)}<span>${n}</span></div>`).join("");
  [...$("barrasLogin").querySelectorAll("svg")].forEach((s, i) => atualizarCaixa(s, mini[i][1], 25, mini[i][2], `Torre ${mini[i][0]}`));
}
vitrine();
$("som").innerHTML = icone("sino");
$("enviarMsg").innerHTML = icone("enviar");

// a capa aparece por partes conforme a pessoa rola
const revelar = "IntersectionObserver" in window && !semMovimento()
  ? new IntersectionObserver((itens) => itens.forEach((i) => { if (i.isIntersecting) { i.target.classList.add("visivel"); revelar.unobserve(i.target); } }), { rootMargin: "0px 0px -8% 0px" })
  : null;
document.querySelectorAll("[data-revela]").forEach((el) => (revelar ? revelar.observe(el) : el.classList.add("visivel")));

// ------------------------------------------------------------ carregamento sob demanda
function carregarBanco() {
  carregandoBanco ??= import("./banco.js").then((m) => {
    banco = m.iniciar({
      local: LOCAL,
      aoMudar: (info) => { if (info?.semAcesso) st.semAcesso = true; agendar(); },
      aoUsuario: (u) => {
        st.usuario = u;
        if (u) { $("avatar").textContent = (u.email || "?")[0].toUpperCase(); $("nomeUsuario").textContent = (u.email || "").split("@")[0]; }
        $("entrarCapa").textContent = u ? "Ir para o painel" : "Entrar";
        $("entrarCapa").href = u ? "#/painel" : "#/entrar";
        rota();
      },
    });
    return banco;
  });
  return carregandoBanco;
}
const carregarTelas = () => (carregandoTelas ??= import("./telas.js").then((m) => (telas = m)));
// na capa, o Firebase vem quando o navegador fica livre, só para saber se já há sessão
const quandoLivre = (f) => setTimeout(() => (window.requestIdleCallback || setTimeout)(f), 2000);

// ------------------------------------------------------------ rotas, com a tela anterior saindo e a nova chegando
function trocar(mudar, entreTelas) {
  if (!document.startViewTransition || semMovimento() || st.tela === null) { mudar(); return; }
  if (entreTelas) raiz.classList.add("trocando-rota");
  const t = document.startViewTransition(mudar);
  t.finished.finally(() => raiz.classList.remove("trocando-rota"));
}
function rota() {
  const r = location.hash.replace(/^#\/?/, "");
  const doSistema = r === "painel" || r === "dados" || r === "diagnostico";
  if (doSistema || r === "entrar") carregarBanco();
  if (doSistema) carregarTelas().then(agendar);
  if (doSistema && st.usuario === null) { location.replace("#/entrar"); return; }
  if (r === "entrar" && st.usuario) { location.replace("#/painel"); return; }
  if (["historia", "como", "quem", "documentos"].includes(r)) { if (st.tela !== "capa") location.replace("#/"); else $(r)?.scrollIntoView({ behavior: semMovimento() ? "auto" : "smooth" }); return; }
  const tela = r === "entrar" ? "login" : doSistema ? "app" : "capa";
  const vista = doSistema ? r : null;
  if (tela === st.tela && vista === st.vista) return;
  const entreTelas = tela !== st.tela;
  trocar(() => {
    $("telaCapa").hidden = tela !== "capa";
    $("telaLogin").hidden = tela !== "login";
    $("telaApp").hidden = tela !== "app";
    $("vistaPainel").hidden = vista !== "painel";
    $("vistaDados").hidden = vista !== "dados";
    $("vistaDiag").hidden = vista !== "diagnostico";
    for (const [aba, v] of [["abaPainel", "painel"], ["abaDados", "dados"], ["abaDiag", "diagnostico"]]) {
      if (vista === v) $(aba).setAttribute("aria-current", "page"); else $(aba).removeAttribute("aria-current");
    }
    document.title = { capa: "Nível · controle completo da água do condomínio", login: "Entrar · Nível", app: ({ dados: "Dados", diagnostico: "Diagnóstico" }[vista] || "Painel") + " · Nível" }[tela];
    st.tela = tela; st.vista = vista;
    if (entreTelas) scrollTo(0, 0);
    telas?.invalidarGrafico();
    desenhar();
  }, entreTelas);
  if (tela === "capa" && !carregandoBanco) quandoLivre(() => carregarBanco());
}
addEventListener("hashchange", rota);

// ------------------------------------------------------------ login
$("formLogin").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("erroLogin").textContent = "";
  $("botaoEntrar").classList.add("carregando-btn");
  try {
    await (await carregarBanco()).entrar($("email").value.trim(), $("senha").value);
    location.hash = "#/painel";
  } catch (erro) {
    $("erroLogin").textContent = {
      "auth/too-many-requests": "Muitas tentativas. Espere um pouco e tente de novo.",
      "auth/network-request-failed": "Sem conexão com a internet. Confira a rede e tente de novo.",
      "auth/user-disabled": "Esta conta foi desativada.",
      "auth/invalid-email": "Esse e-mail não parece válido.",
    }[erro.code] || "E-mail ou senha incorretos.";
  } finally { $("botaoEntrar").classList.remove("carregando-btn"); }
});
$("esqueci").addEventListener("click", async () => {
  const email = $("email").value.trim();
  if (!email) { $("erroLogin").textContent = "Escreva o seu e-mail primeiro."; return; }
  try { await (await carregarBanco()).esqueci(email); } catch { /* não revela se a conta existe */ }
  $("erroLogin").textContent = "Se a conta existir, o e-mail para trocar a senha chega em instantes.";
});
$("sair").addEventListener("click", async () => {
  await banco.sair();
  st.alvo = null;
  for (const id of ["kpis", "alvo", "comandos", "filtroTorres", "resumo", "legenda", "tabela", "eventos", "grafico", "alertaAtivo",
    "diagTorres", "diagPistas", "diagKpis", "diagGrafico", "diagBoots", "diagLogs"]) $(id).innerHTML = "";
  $("torres").innerHTML = '<p class="vazio" id="semTorres" hidden></p>';
  $("mensagem").value = "";
  location.hash = "#/";
});

// ------------------------------------------------------------ desenho
function agendar() { if (!quadro) quadro = requestAnimationFrame(() => { quadro = 0; desenhar(); }); }
function desenhar() {
  if (st.tela !== "app" || !telas) return;
  const lista = banco ? [...banco.caixas.values()] : [];
  let on = 0;
  for (const c of lista) {
    const antes = c.estado;
    c.estado = banco.estadoDe(c);
    if (banco.online(c)) { on++; if (c.estado === "critico" && antes && antes !== "critico") bipes(); }
  }
  if (!st.alvo || !lista.some((c) => c.id === st.alvo)) st.alvo = lista[0]?.id || null;
  const chip = $("chipOnline");
  chip.className = "chip " + (on ? "normal" : "offline");
  chip.lastElementChild.textContent = banco?.acessoPronto ? `${on} de ${lista.length} online` : "conectando";
  const h = new Date().getHours();
  $("saudacao").textContent = `${h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite"}${$("nomeUsuario").textContent ? ", " + $("nomeUsuario").textContent : ""}`;
  const ctx = {
    online: (c) => banco.online(c), limiteDe: (c) => banco.limiteDe(c), nivelDe: (c) => banco.nivelDe(c), agora: () => (banco ? banco.agora() : Date.now()),
    acessoPronto: !!banco?.acessoPronto && st.usuario, alvo: st.alvo, periodoMs: PERIODOS[st.periodo],
  };
  if (st.semAcesso) { $("frase").textContent = "Esta conta não é de administradora, e por isso não vê as caixas."; return; }
  if (st.vista === "painel") telas.painel(lista, ctx);
  if (st.vista === "dados") {
    banco?.historico(PERIODOS[st.periodo]); // o histórico só desce quando a aba Dados abre
    telas.dados(lista, ctx, st);
  }
  if (st.vista === "diagnostico") {
    banco?.diagnostico(); // o diagnóstico só desce quando a aba abre
    telas.diagnostico(lista, ctx, st);
  }
}

// ------------------------------------------------------------ comandos
function aviso(texto) {
  const t = $("toast");
  clearTimeout(aviso.t); clearTimeout(aviso.s);
  t.classList.remove("saindo"); t.textContent = texto; t.hidden = false;
  aviso.t = setTimeout(() => { t.classList.add("saindo"); aviso.s = setTimeout(() => { t.hidden = true; }, 220); }, 3200);
}
async function enviarComando(torre, tipo, valor) {
  if (!torre || !banco) return false;
  try {
    await banco.comando(torre, tipo, valor, st.usuario.email);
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
$("fLimite").addEventListener("submit", (e) => { e.preventDefault(); enviarComando(st.alvo, "limite", Number($("limite").value)); delete $("limite").dataset.mexido; });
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
  if (b) { st.filtro = b.dataset.filtro; telas?.invalidarGrafico(); agendar(); }
});
document.querySelectorAll("[data-metrica]").forEach((b) => b.addEventListener("click", () => {
  st.metrica = b.dataset.metrica;
  document.querySelectorAll("[data-metrica]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  telas?.invalidarGrafico(); agendar();
}));
document.querySelectorAll("[data-periodo]").forEach((b) => b.addEventListener("click", () => {
  st.periodo = b.dataset.periodo;
  document.querySelectorAll("[data-periodo]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  telas?.invalidarGrafico(); agendar();
}));
$("csv").addEventListener("click", () => {
  if (!banco) return;
  const ini = banco.agora() - PERIODOS[st.periodo];
  const campos = ["nivel", "temperatura", "umidade", "luz", "som", "vibracao"];
  const linhas = [["torre", "data_hora", ...campos].join(";")];
  for (const c of banco.caixas.values()) {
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

// ------------------------------------------------------------ diagnóstico: torre, métrica e o JSON para analisar fora
$("diagTorres").addEventListener("click", (e) => {
  const b = e.target.closest("[data-diag-torre]");
  if (b) { st.diagTorre = b.dataset.diagTorre; telas?.invalidarGrafico(); agendar(); }
});
document.querySelectorAll("[data-diag-metrica]").forEach((b) => b.addEventListener("click", () => {
  st.diagMetrica = b.dataset.diagMetrica;
  document.querySelectorAll("[data-diag-metrica]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  telas?.invalidarGrafico(); agendar();
}));
$("baixarDiag").addEventListener("click", () => {
  const c = banco?.caixas.get(st.diagTorre);
  if (!c) return;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify({ torre: c.id, baixadoEm: new Date(banco.agora()).toISOString(), diag: c.diag, boots: c.boots, logs: c.logs }, null, 1)], { type: "application/json" }));
  a.download = `diagnostico-${c.id}.json`;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
});

// ------------------------------------------------------------ som do alarme
const contextoAudio = () => (audio = audio || new (window.AudioContext || window.webkitAudioContext)());
function bipes() {
  if (!st.som) return;
  contextoAudio();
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
  if (st.som) contextoAudio().resume();
  aviso(st.som ? "Som do alarme ligado." : "Som do alarme desligado.");
});

// ------------------------------------------------------------ app instalável (PWA)
// O sw.js guarda só a casca do sistema para abrir rápido; os dados do Firebase nunca passam pelo cache.
if ("serviceWorker" in navigator) addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => {}));
const instalado = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const iphone = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
let pedidoInstalar = null;
addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); pedidoInstalar = e; $("instalar").hidden = false; });
addEventListener("appinstalled", () => { pedidoInstalar = null; $("instalar").hidden = true; });
// o Safari não oferece a instalação por código: o botão mostra como adicionar à Tela de Início
if (iphone && !instalado()) $("instalar").hidden = false;
$("instalar").addEventListener("click", async () => {
  if (pedidoInstalar) {
    const pedido = pedidoInstalar;
    pedidoInstalar = null;
    pedido.prompt();
    await pedido.userChoice;
    $("instalar").hidden = true; // se a pessoa recusar, o navegador oferece de novo mais tarde (beforeinstallprompt)
    return;
  }
  if (iphone) $("dicaIos").hidden = false;
});
$("fecharDicaIos").addEventListener("click", () => { $("dicaIos").hidden = true; });

setInterval(agendar, 1000);
// reassinar o histórico a cada 5 min evita acumular o dia inteiro com a página aberta
setInterval(() => banco?.renovarHistorico(), 5 * 60e3);
addEventListener("resize", () => { telas?.invalidarGrafico(); agendar(); });
rota();
