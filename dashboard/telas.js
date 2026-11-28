// O Painel e os Dados, desenhados a partir dos dados do banco. Carregado só quando a pessoa entra no sistema.
import { nomeTorre, hora, horaSeg, relativo, esc, num, icone, caixa, atualizarCaixa, desenharGrafico } from "./visual.js";
import { estadoPorNivel, tampaAberta, categoriaReinicio, pistasDiagnostico, BLOCO_TLS } from "./regras.js";

const $ = (id) => document.getElementById(id);
const ROTULO = { normal: "Normal", alerta: "Atenção", critico: "Crítico", offline: "Sem sinal" };
const esq = (estilo, classe = "") => `<div class="esq ${classe}" style="${estilo}"></div>`;

// ------------------------------------------------------------ skeleton: o lugar do que ainda está chegando
function esqueletoPainel() {
  $("frase").innerHTML = esq("width: min(420px, 70vw); height: 34px; margin-top: 6px");
  $("kpis").innerHTML = '<div class="kpi esq"></div>'.repeat(4);
  if (!$("torres").querySelector(".torre-esq")) {
    $("torres").innerHTML = Array.from({ length: 3 }, () => `<div class="cartao torre torre-esq" aria-hidden="true">
      <div class="torre-topo">${esq("width: 90px; height: 22px")}${esq("width: 72px; height: 26px; border-radius: 999px")}</div>
      ${esq("", "tanque")}${esq("width: 120px; height: 44px")}
      <div class="medidas">${esq("height: 52px").repeat(4)}</div></div>`).join("") + '<p class="vazio" id="semTorres" hidden></p>';
  }
  $("alertaAtivo").className = "cartao alerta-ativo tranquilo";
  $("alertaAtivo").innerHTML = `${esq("width: 40px; height: 40px; flex: none")}<div style="flex:1;display:grid;gap:8px">${esq("width: 70%", "esq-linha")}${esq("width: 90%", "esq-linha")}</div>`;
}

export function esqueletoDados() {
  $("resumo").innerHTML = '<div class="esq"></div>'.repeat(4);
  $("tabela").innerHTML = Array.from({ length: 6 }, () => `<tr>${`<td>${esq("", "esq-linha")}</td>`.repeat(6)}</tr>`).join("");
  $("eventos").innerHTML = Array.from({ length: 4 }, () => `<li>${esq("width: 10px; height: 10px; border-radius: 50%; flex: none")}<div style="display:grid;gap:6px">${esq("width: 80%", "esq-linha")}${esq("width: 40%", "esq-linha")}</div></li>`).join("");
  if (!$("grafico").parentElement.querySelector(".grafico-esq")) $("grafico").insertAdjacentHTML("afterend", '<div class="esq grafico-esq"></div>');
}

// ------------------------------------------------------------ Painel
function frase(lista, ctx) {
  if (!lista.length) return "Nenhuma torre cadastrada ainda.";
  const on = lista.filter(ctx.online);
  if (!on.length) return "Nenhuma placa está mandando dados agora.";
  const crit = on.filter((c) => c.estado === "critico"), at = on.filter((c) => c.estado === "alerta");
  if (crit.length === 1) return `A ${nomeTorre(crit[0].id)} está abaixo do limite.`;
  if (crit.length > 1) return `${crit.length} torres estão abaixo do limite.`;
  if (at.length === 1) return `A ${nomeTorre(at[0].id)} está perto do limite.`;
  if (at.length > 1) return `${at.length} torres estão perto do limite.`;
  return on.length === lista.length ? "Todas as caixas estão abastecidas." : "As caixas online estão abastecidas.";
}

function cartaoTorre(c, ordem) {
  const el = document.createElement("article");
  el.className = "cartao torre entra";
  el.style.setProperty("--i", ordem);
  el.dataset.id = c.id;
  el.innerHTML = `<div class="torre-topo"><h2>${nomeTorre(c.id)}</h2><span class="chip"><i></i><span></span></span></div>
    <div class="torre-corpo"><div class="torre-caixa">${caixa(nomeTorre(c.id))}</div>
      <div class="torre-info"><div class="torre-leitura"><strong class="pct">--</strong><div><div class="lim"></div><div class="visto"></div></div></div>
      <dl class="medidas"></dl></div></div>`;
  return el;
}

function medidas(l) {
  const tampa = tampaAberta(l), bomba = l.bombaLigada;
  return [
    ["Temperatura", l.temperatura == null ? "--" : `${num(l.temperatura, 1)} °C`, false],
    ["Umidade", l.umidade == null ? "--" : `${Math.round(l.umidade)}%`, l.umidade >= 85],
    ["Tampa", tampa == null ? "--" : tampa ? "Aberta" : "Fechada", !!tampa],
    ["Bomba", bomba == null ? "--" : bomba ? "Ligada" : "Parada", false],
  ].map(([r, v, ruim]) => `<div><dt>${r}</dt><dd class="${ruim ? "ruim" : ""}">${v}</dd></div>`).join("");
}

export function painel(lista, ctx) {
  // ainda sem a lista de torres, ou sem a primeira leitura de nenhuma: o skeleton segura o lugar
  const carregando = !ctx.acessoPronto || (lista.length && lista.every((c) => c.latest === undefined));
  if (carregando) { esqueletoPainel(); comandos(lista, ctx); return; }
  $("torres").querySelectorAll(".torre-esq").forEach((e) => e.remove());
  const on = lista.filter(ctx.online);
  $("frase").textContent = frase(lista, ctx);
  const media = on.length ? Math.round(on.reduce((s, c) => s + ctx.nivelDe(c), 0) / on.length) + "%" : "--";
  const crit = on.filter((c) => c.estado === "critico").length;
  $("kpis").innerHTML = [["Torres", lista.length, "var(--tinta)"], ["Online", on.length, "var(--ok-texto)"],
    ["Críticas", crit, crit ? "var(--critico-texto)" : "var(--tinta)"], ["Nível médio", media, "var(--tinta)"]]
    .map(([r, v, cor]) => `<div class="kpi"><small>${r}</small><strong style="color:${cor}">${v}</strong></div>`).join("");
  $("semTorres").hidden = lista.length > 0;
  $("semTorres").textContent = "Nenhuma torre cadastrada ainda.";

  lista.forEach((c, i) => {
    if (c.latest === undefined) return; // essa torre ainda não respondeu
    if (!c.el) {
      c.el = cartaoTorre(c, i);
      const depois = [...$("torres").querySelectorAll(".torre")].find((x) => x.dataset.id > c.id);
      $("torres").insertBefore(c.el, depois || $("semTorres"));
    }
    const ok = ctx.online(c), e = ok ? c.estado : "offline", l = c.latest || {};
    const nivel = ctx.nivelDe(c), lim = ctx.limiteDe(c), visto = c.status?.vistoPorUltimo;
    c.el.classList.remove("normal", "alerta", "critico", "offline");
    c.el.classList.add(e);
    const chip = c.el.querySelector(".chip");
    chip.className = `chip ${e}`;
    chip.lastElementChild.textContent = ROTULO[e];
    atualizarCaixa(c.el.querySelector("svg"), nivel, lim, e, `Caixa d'água da ${nomeTorre(c.id)} com ${nivel}%`);
    c.el.querySelector(".pct").textContent = l.nivel == null ? "--" : `${nivel}%`;
    c.el.querySelector(".lim").textContent = `limite mínimo ${lim}%`;
    const v = c.el.querySelector(".visto");
    v.className = "visto" + (ok ? "" : " ruim");
    v.textContent = !visto ? "aguardando a placa" : ok ? `atualizado ${relativo(ctx.agora() - visto)}` : `sem sinal ${relativo(ctx.agora() - visto)}`;
    c.el.querySelector(".medidas").innerHTML = medidas(l);
  });
  alertaAtivo(lista, ctx);
  comandos(lista, ctx);
}

function alertaAtivo(lista, ctx) {
  const on = lista.filter(ctx.online);
  const pior = on.find((c) => c.estado === "critico") || on.find((c) => c.estado === "alerta");
  const box = $("alertaAtivo");
  if (!pior) {
    const off = lista.filter((c) => !ctx.online(c) && c.status?.vistoPorUltimo);
    box.className = "cartao alerta-ativo tranquilo";
    box.innerHTML = `<span class="bola">${icone("ok", 20)}</span><div><b>Tudo certo</b><p>${on.length ? "As caixas online estão acima do limite." : "Aguardando as placas."}` +
      `${off.length ? ` ${off.map((c) => nomeTorre(c.id)).join(", ")} sem sinal.` : ""}</p></div>`;
    return;
  }
  const evento = [...pior.eventos].reverse().find((e) => /critico|alerta/.test(e.tipo));
  const reconhecido = evento?.reconhecido;
  const critico = pior.estado === "critico";
  box.className = "cartao alerta-ativo" + (critico ? "" : " atencao");
  box.innerHTML = `<span class="bola">${icone("alerta", 20)}</span>
    <div style="flex:1;min-width:0"><b>${nomeTorre(pior.id)} ${critico ? "no nível crítico" : "perto do limite"}</b>
    <p>${ctx.nivelDe(pior)}%, ${critico ? "abaixo" : "perto"} do limite de ${ctx.limiteDe(pior)}%${evento?.ts ? `, desde ${hora(evento.ts)}` : ""}${reconhecido ? " · reconhecido" : ""}</p>
    <button class="btn pequeno ${critico ? "perigo" : ""}" data-reconhecer="${esc(pior.id)}" ${reconhecido ? "disabled" : ""}>${reconhecido ? "Alarme reconhecido" : "Reconhecer alarme"}</button></div>`;
}

const NOMES_CMD = { limite: "Limite", mensagem: "Mensagem", reconhecer: "Reconhecer alarme", bomba: "Bomba" };
function comandos(lista, ctx) {
  const alvo = lista.map((c) => `<button data-torre="${esc(c.id)}" aria-pressed="${c.id === ctx.alvo}" title="${nomeTorre(c.id)}">${esc(nomeTorre(c.id).replace("Torre ", ""))}</button>`).join("");
  if ($("alvo").innerHTML !== alvo) $("alvo").innerHTML = alvo;
  const c = lista.find((x) => x.id === ctx.alvo);
  if (!c) { $("comandos").innerHTML = ""; return; }
  const lim = $("limite");
  if (document.activeElement !== lim && !lim.dataset.mexido) { lim.value = ctx.limiteDe(c); $("limiteSaida").textContent = ctx.limiteDe(c) + "%"; }
  const bomba = $("chBomba");
  if (bomba.dataset.enviando !== c.id) bomba.setAttribute("aria-pressed", String(!!c.latest?.bombaLigada));
  $("comandos").innerHTML = !c.comandos.length ? `<li class="vazio">Nenhum comando para a ${nomeTorre(c.id)}.</li>`
    : [...c.comandos].reverse().map((k) => {
      const valor = k.tipo === "limite" ? `${k.valor}%` : k.tipo === "bomba" ? (k.valor ? "ligar" : "desligar") : k.tipo === "mensagem" ? `"${k.valor}"` : "";
      const est = k.estado === "executado" ? `executado ${k.executadoEm ? hora(k.executadoEm) : ""}` : k.estado === "vencido" ? "vencido" : "pendente";
      return `<li><span><b>${esc(NOMES_CMD[k.tipo] || k.tipo)} ${esc(valor)}</b> <span>· ${k.criadoEm ? hora(k.criadoEm) : ""}</span></span><span class="est ${esc(k.estado)}">${esc(est)}</span></li>`;
    }).join("");
}

// ------------------------------------------------------------ Dados
const EVENTOS = {
  nivel_critico: ["Nível crítico", "#E5484D"], nivel_alerta: ["Nível de atenção", "#F5A524"],
  normalizado: ["Voltou ao normal", "#12A57A"],
  tampa_aberta: ["Tampa aberta", "#E5484D"], vazamento: ["Possível vazamento", "#E5484D"],
  bomba_ligada: ["Bomba ligou", "#4D84FF"],
  vibracao: ["Vibração forte", "#F5A524"], ruido: ["Ruído alto", "#F5A524"],
};
const METRICAS = {
  nivel: { titulo: "Nível", unidade: "%", min: 0, max: 100, casas: 0 },
  temperatura: { titulo: "Temperatura", unidade: " °C", casas: 1 },
  umidade: { titulo: "Umidade", unidade: "%", min: 0, max: 100, casas: 0 },
};
let chaveGrafico = "", chaveFiltro = "";

export function dados(lista, ctx, st) {
  const filtros = [["todas", "Todas", "var(--tinta)"], ...lista.map((c) => [c.id, nomeTorre(c.id), c.cor])]
    .map(([id, nome, cor]) => `<button data-filtro="${esc(id)}" aria-pressed="${st.filtro === id}"><i style="background:${cor}"></i>${esc(nome)}</button>`).join("");
  if ($("filtroTorres").innerHTML !== filtros) $("filtroTorres").innerHTML = filtros;
  const sel = st.filtro === "todas" ? lista : lista.filter((c) => c.id === st.filtro);
  // enquanto o histórico do período não desceu, o skeleton segura o lugar
  if (!ctx.acessoPronto || sel.some((c) => !c.historicoPronto)) { esqueletoDados(); chaveGrafico = ""; return; }
  $("grafico").parentElement.querySelector(".grafico-esq")?.remove();
  const ini = ctx.agora() - ctx.periodoMs, fim = ctx.agora();
  const pontos = sel.flatMap((c) => c.historico.filter((p) => p.ts >= ini).map((p) => ({ ...p, torre: c.id, limite: ctx.limiteDe(c) })));
  const comNivel = pontos.filter((p) => p.nivel != null);
  const menor = comNivel.reduce((a, b) => (a && a.nivel <= b.nivel ? a : b), null);
  const maior = comNivel.reduce((a, b) => (a && a.nivel >= b.nivel ? a : b), null);
  const alarmes = sel.flatMap((c) => c.eventos).filter((e) => e.ts >= ini && /critico|alerta|tampa|vazamento/.test(e.tipo));
  $("resumo").innerHTML = [
    ["Leituras no período", pontos.length, `${sel.length} ${sel.length === 1 ? "torre" : "torres"}`],
    ["Menor nível", menor ? `${Math.round(menor.nivel)}%` : "--", menor ? `${nomeTorre(menor.torre)} às ${hora(menor.ts)}` : "sem leituras"],
    ["Maior nível", maior ? `${Math.round(maior.nivel)}%` : "--", maior ? `${nomeTorre(maior.torre)} às ${hora(maior.ts)}` : "sem leituras"],
    ["Alarmes", alarmes.length, `${alarmes.filter((e) => !e.reconhecido).length} sem reconhecer`],
  ].map(([r, v, d]) => `<div><small>${r}</small><strong>${v}</strong><br><span>${esc(d)}</span></div>`).join("");

  const m = METRICAS[st.metrica];
  $("tituloGrafico").textContent = `${m.titulo} ${st.filtro === "todas" ? "das torres" : "da " + nomeTorre(st.filtro)}`;
  $("legenda").innerHTML = sel.map((c) => `<span><i style="background:${c.cor}"></i>${nomeTorre(c.id)}</span>`).join("") +
    (st.metrica === "nivel" ? '<span><i style="background:none;border-top:2px dashed var(--apagado);height:0"></i>limite mínimo</span>' : "");
  const filtro = [st.metrica, st.periodo, st.filtro].join("|");
  const ultimo = sel.map((c) => `${c.id}:${c.historico.length}:${c.historico[c.historico.length - 1]?.ts || 0}:${ctx.limiteDe(c)}`).join(",");
  const chave = [filtro, ultimo, Math.floor(fim / 15000), innerWidth].join("|");
  if (chave !== chaveGrafico) {
    chaveGrafico = chave;
    const animar = filtro !== chaveFiltro; // as linhas se desenham só quando o filtro muda, não a cada leitura nova
    chaveFiltro = filtro;
    desenharGrafico($("grafico"), $("dica"), sel.map((c) => ({
      nome: nomeTorre(c.id), cor: c.cor, limite: st.metrica === "nivel" ? ctx.limiteDe(c) : undefined,
      pontos: c.historico.filter((p) => p[st.metrica] != null).map((p) => ({ t: p.ts, v: Number(p[st.metrica]) })),
    })), { ...m, ini, fim, animar });
  }

  const linhas = comNivel.sort((a, b) => b.ts - a.ts).slice(0, 80);
  $("tabela").innerHTML = !linhas.length ? '<tr><td colspan="6" class="vazio">Sem leituras neste período.</td></tr>' : linhas.map((p) => {
    const e = estadoPorNivel(p.nivel, p.limite);
    return `<tr><td>${horaSeg(p.ts)}</td><td class="forte">${nomeTorre(p.torre)}</td><td class="forte">${Math.round(p.nivel)}%</td>` +
      `<td>${p.temperatura == null ? "--" : num(p.temperatura, 1) + " °C"}</td><td>${p.umidade == null ? "--" : Math.round(p.umidade) + "%"}</td>` +
      `<td><span class="chip ${e}" style="padding:4px 9px;font-size:12px">${ROTULO[e]}</span></td></tr>`;
  }).join("");

  const evs = sel.flatMap((c) => c.eventos).sort((a, b) => (b.ts || 0) - (a.ts || 0)).slice(0, 40);
  $("eventos").innerHTML = !evs.length ? '<li class="vazio">Nenhum evento ainda.</li>' : evs.map((e) => {
    const [txt, cor] = EVENTOS[e.tipo] || [String(e.tipo).replaceAll("_", " "), "var(--apagado)"];
    const valor = e.valor != null && e.valor !== "" ? `${esc(e.valor)}${typeof e.valor === "number" ? "%" : ""}` : "";
    return `<li><span class="ponto" style="background:${cor}"></span><div><strong>${esc(txt)} na ${nomeTorre(e.torre)}</strong>` +
      `<small>${valor}${e.reconhecido ? `${valor ? " · " : ""}reconhecido` : ""}</small></div><time>${e.ts ? hora(e.ts) : ""}</time></li>`;
  }).join("");
}

export function invalidarGrafico() { chaveGrafico = ""; chaveDiag = ""; }

// ------------------------------------------------------------ Diagnóstico: por que a placa fica offline
const CAUSA = { energia: ["Energia", "critico"], travamento: ["Travou", "critico"], reinicio: ["Reinício próprio", "alerta"], panico: ["Pânico", "critico"] };
const LOG = {
  boot: ["Ligou", "var(--acao)"], wifi_tentando: ["Tentando o Wi-Fi", "var(--apagado)"], wifi_conectou: ["Wi-Fi conectou", "#12A57A"],
  wifi_caiu: ["Wi-Fi caiu", "#E5484D"], nuvem_caiu: ["Nuvem caiu", "#E5484D"], nuvem_voltou: ["Nuvem voltou", "#12A57A"],
  req_falha: ["Requisição falhou", "#F5A524"], req_lenta: ["Requisição lenta", "#F5A524"], laco_parou: ["Laço parado", "#F5A524"],
  rede_presa: ["Rede presa", "#E5484D"], reinicio: ["Reinício pedido", "#E5484D"], excecao: ["Exceção", "#E5484D"],
};
const METRICAS_DIAG = {
  idfBloco: { titulo: "Maior bloco livre (memória do TLS)", unidade: " KB", casas: 0, conv: (v) => v / 1024, limite: BLOCO_TLS / 1024 },
  rssi: { titulo: "Sinal do Wi-Fi", unidade: " dBm", casas: 0, conv: (v) => v },
  latMax: { titulo: "Requisição mais lenta do minuto", unidade: " ms", casas: 0, conv: (v) => v },
  lacoMax: { titulo: "Maior parada do laço principal", unidade: " ms", casas: 0, conv: (v) => v },
  heapLivre: { titulo: "Heap livre do Python", unidade: " KB", casas: 0, conv: (v) => v / 1024 },
};
const kb = (v) => (v == null ? "--" : `${Math.round(v / 1024)} KB`);
const duracao = (s) => (s == null ? "--" : s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min` : s < 86400 ? `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min` : `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h`);
const detalhes = (l) => Object.entries(l).filter(([k, v]) => !["id", "k", "b", "u", "t", "ts"].includes(k) && v != null && v !== "")
  .map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ");
let chaveDiag = "";

export function diagnostico(lista, ctx, st) {
  if (!st.diagTorre || !lista.some((c) => c.id === st.diagTorre)) st.diagTorre = lista[0]?.id || null;
  const botoes = lista.map((c) => `<button data-diag-torre="${esc(c.id)}" aria-pressed="${c.id === st.diagTorre}"><i style="background:${c.cor}"></i>${esc(nomeTorre(c.id))}</button>`).join("");
  if ($("diagTorres").innerHTML !== botoes) $("diagTorres").innerHTML = botoes;
  const c = lista.find((x) => x.id === st.diagTorre);
  if (!ctx.acessoPronto || (c && !c.diagPronto)) {
    $("diagPistas").innerHTML = esq("width: 70%", "esq-linha");
    $("diagKpis").innerHTML = '<div class="esq"></div>'.repeat(8);
    return;
  }
  if (!c) { $("diagPistas").textContent = "Nenhuma torre cadastrada ainda."; $("diagKpis").innerHTML = ""; return; }
  const d = c.diag, boots = c.boots || [], logs = c.logs || [];

  // pistas: o que os dados apontam, e se o diagnóstico está velho
  const idade = d?.ts ? ctx.agora() - d.ts : null;
  const velho = idade != null && idade > 60e3 ? `<p class="diag-velho">Diagnóstico de ${hora(d.ts)}: a placa não manda há ${relativo(idade).replace("há ", "")}. O que aconteceu nesse tempo chega quando ela voltar (fica guardado na flash).</p>` : "";
  $("diagPistas").innerHTML = (d ? "" : '<p class="vazio">Esta placa ainda não mandou diagnóstico. Grave o firmware 1.1.0 e publique as regras novas.</p>') + velho +
    `<ul>${pistasDiagnostico(boots, logs, d).map((p) => `<li class="${p.nivel}">${esc(p.texto)}</li>`).join("")}</ul>`;

  const cat = categoriaReinicio(d?.causa, d?.suspeita);
  const erros = d?.erros ? Object.entries(d.erros).map(([k, v]) => `${k} ${v}`).join(", ") : "sem falhas";
  $("diagKpis").innerHTML = [
    ["Ligada há", duracao(d?.uptime), `boot ${d?.boot ?? "--"} · firmware ${d?.versao || "--"}`, false],
    ["Último reinício", CAUSA[cat]?.[0] || d?.causa || "--", d?.suspeita || "", cat === "energia" || cat === "travamento" || cat === "panico"],
    ["Memória do TLS", kb(d?.idfBloco), `maior bloco livre · mín. já visto ${kb(d?.idfMin)}`, d?.idfBloco != null && d.idfBloco < BLOCO_TLS],
    ["Heap e flash", kb(d?.heapLivre), `heap Python livre · flash ${kb(d?.flashLivre)}`, d?.flashLivre != null && d.flashLivre < 64 * 1024],
    ["Wi-Fi", d?.rssi == null ? "--" : `${d.rssi} dBm`, `${d?.wifiQuedas ?? 0} queda(s)${d?.wifiMotivo ? " · " + d.wifiMotivo : ""}${d?.ssid ? " · " + d.ssid + (d.canal ? " canal " + d.canal : "") : ""}`, d?.rssi != null && d.rssi <= -78],
    ["Nuvem", `${d?.reqFalha ?? 0} falha(s)`, `${d?.reqOk ?? 0} ok · ${erros}`, !!d?.reqFalha && d.reqFalha > (d.reqOk || 0) / 20],
    ["Latência", d?.latMedia == null ? "--" : `${d.latMedia} ms`, `média do minuto · máx. ${d?.latMax ?? "--"} ms`, d?.latMax >= 5000],
    ["Laço e rede", d?.lacoMax == null ? "--" : `${d.lacoMax} ms`, `maior parada do laço · rede: ${d?.fase || "--"}${d?.faseS ? ` há ${d.faseS} s` : ""}`, d?.lacoMax >= 1500],
  ].map(([r, v, sub, ruim]) => `<div class="${ruim ? "ruim" : ""}"><small>${r}</small><strong>${esc(v)}</strong><br><span>${esc(sub)}</span></div>`).join("");

  // gráfico das amostras (uma por minuto)
  const m = METRICAS_DIAG[st.diagMetrica] || METRICAS_DIAG.idfBloco;
  const amostras = logs.filter((l) => l.k === "amostra" && l.ts && l[st.diagMetrica] != null);
  const fim = ctx.agora(), ini = amostras.length ? Math.min(amostras[0].ts, fim - 15 * 60e3) : fim - 60 * 60e3;
  $("diagTitulo").textContent = `${m.titulo} · ${nomeTorre(c.id)}`;
  const chave = [c.id, st.diagMetrica, amostras.length, amostras.at(-1)?.ts, Math.floor(fim / 60e3), innerWidth].join("|");
  if (chave !== chaveDiag) {
    const animar = !chaveDiag.startsWith(`${c.id}|${st.diagMetrica}|`);
    chaveDiag = chave;
    desenharGrafico($("diagGrafico"), $("diagDica"), [{ nome: nomeTorre(c.id), cor: c.cor, limite: m.limite,
      pontos: amostras.map((l) => ({ t: l.ts, v: m.conv(Number(l[st.diagMetrica])) })) }], { ...m, ini, fim, animar });
  }

  // reinícios
  $("diagBoots").innerHTML = !boots.length ? '<tr><td colspan="6" class="vazio">Nenhum reinício registrado ainda.</td></tr>' : [...boots].reverse().map((b) => {
    const k = categoriaReinicio(b.causa, b.suspeita), [rot, cls] = CAUSA[k] || [b.causa, "offline"];
    const ant = b.anterior || {};
    return `<tr><td>${b.inicio || b.ts ? horaSeg(b.inicio || b.ts) + " " + new Date(b.inicio || b.ts).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" }) : "--"}</td>` +
      `<td class="forte">${esc(b.boot)}</td><td><span class="chip ${cls}" style="padding:4px 9px;font-size:12px">${esc(rot)}</span></td>` +
      `<td>${duracao(b.foraS)}</td><td>${ant.u != null ? "ligada " + duracao(ant.u) : "--"}${ant.f ? ` · ${esc(ant.f)}` : ""}</td>` +
      `<td class="quebra">${esc(b.suspeita || "")}${b.excecao ? `<br><small>${esc(String(b.excecao).trim().split("\n").at(-1))}</small>` : ""}</td></tr>`;
  }).join("");

  // log da placa (sem as amostras, que estão no gráfico)
  const evs = logs.filter((l) => l.k !== "amostra").reverse().slice(0, 120);
  $("diagLogs").innerHTML = !evs.length ? '<li class="vazio">Nenhum evento ainda.</li>' : evs.map((l) => {
    const [txt, cor] = LOG[l.k] || [String(l.k).replaceAll("_", " "), "var(--apagado)"];
    return `<li><span class="ponto" style="background:${cor}"></span><div><strong>${esc(txt)}</strong><small>${esc(detalhes(l))}</small></div>` +
      `<time title="boot ${esc(l.b)}, ${esc(l.u)} s ligada">${l.ts ? horaSeg(l.ts) : ""}</time></li>`;
  }).join("");
}
