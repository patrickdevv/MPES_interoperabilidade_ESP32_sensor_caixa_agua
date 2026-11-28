// Regras do sistema web que não dependem da tela, com teste em testes/dashboard.test.mjs.

// a mesma regra da placa: crítico até o limite, atenção até 25 pontos acima dele
export const estadoPorNivel = (nivel, limite) => (nivel <= limite ? "critico" : nivel <= limite + 25 ? "alerta" : "normal");

// quem decide a tampa é a placa (luz acima de 90% por 3 s), que manda "tampa" na lista de alarmes.
// A lista some do banco quando está vazia, e pode voltar como objeto {0: ..., 1: ...}
export const tampaAberta = (latest) => (latest?.nivel == null ? null : Object.values(latest.alarmes || {}).includes("tampa"));

// ------------------------------------------------------------ diagnóstico (as mesmas pistas do firebase/baixar_diagnostico.py)
export const BLOCO_TLS = 36 * 1024; // o TLS precisa de ~33 KB contínuos; abaixo disso a conexão falha

// o que a causa do reinício (machine.reset_cause() + rastro, ver firmware/src/diagnostico.py) quer dizer
export function categoriaReinicio(causa, suspeita = "") {
  if (causa === "pwron") return "energia";
  if (causa === "wdt") return "travamento";
  if (causa === "soft") return String(suspeita).startsWith("a placa reiniciou") ? "reinicio" : "panico";
  return causa || "?";
}

const contar = (itens) => itens.reduce((m, x) => ((m[x] = (m[x] || 0) + 1), m), {});
const maisComum = (m) => Object.entries(m).sort((a, b) => b[1] - a[1])[0] || [null, 0];

// [{nivel: "ruim" | "atencao" | "ok", texto}] com o que os dados apontam
export function pistasDiagnostico(boots = [], logs = [], diag = null) {
  const p = [];
  const cats = contar(boots.map((b) => categoriaReinicio(b.causa, b.suspeita)));
  const n = boots.length;
  if (n && (cats.energia || 0) >= Math.max(1, Math.floor(n / 3))) {
    const curtos = boots.filter((b) => b.causa === "pwron" && b.foraS != null && b.foraS < 30).length;
    p.push({ nivel: "ruim", texto: `Energia: ${cats.energia} de ${n} reinícios por queda de energia ou brownout${curtos ? ` (${curtos} voltaram em menos de 30 s, cara de brownout)` : ""}. Teste outra fonte e outro cabo, tire o relé do mesmo hub USB e rode o monitorar_serial.py.` });
  }
  if (cats.travamento) {
    const [fase] = maisComum(contar(boots.filter((b) => b.causa === "wdt").map((b) => b.anterior?.f || "?")));
    p.push({ nivel: "ruim", texto: `Travamento: ${cats.travamento} reinícios pelo watchdog; a fase mais comum antes de travar foi "${fase}".` });
  }
  if (cats.reinicio) p.push({ nivel: "atencao", texto: `A placa se reiniciou ${cats.reinicio} vez(es) sozinha (nuvem parada, exceção ou thread de rede morta).` });
  if (cats.panico) p.push({ nivel: "ruim", texto: `Pânico: ${cats.panico} reinício(s) por erro do sistema. Veja a exceção no boot.` });

  const blocos = logs.map((l) => l.idfBloco).filter(Boolean).concat(diag?.idfBloco ? [diag.idfBloco] : []);
  const falhas = contar(logs.filter((l) => l.k === "req_falha").map((l) => l.classe));
  if (blocos.length && Math.min(...blocos) < BLOCO_TLS) {
    p.push({ nivel: "ruim", texto: `Memória: o maior bloco livre chegou a ${Math.round(Math.min(...blocos) / 1024)} KB, e o TLS precisa de ~33 KB${falhas.memoria ? `; ${falhas.memoria} falha(s) por memória` : ""}.` });
  }
  const quedas = contar(logs.filter((l) => l.k === "wifi_caiu").map((l) => l.motivo));
  const totalQuedas = Object.values(quedas).reduce((a, b) => a + b, 0);
  if (totalQuedas) {
    const [motivo, q] = maisComum(quedas);
    p.push({ nivel: totalQuedas > 2 ? "ruim" : "atencao", texto: `Wi-Fi: ${totalQuedas} queda(s); o motivo mais comum é "${motivo}" (${q}).` });
  }
  const rssi = logs.filter((l) => l.k === "amostra").map((l) => l.rssiMin ?? l.rssi).filter((v) => v != null);
  if (rssi.length && Math.min(...rssi) <= -78) p.push({ nivel: "atencao", texto: `Sinal: o RSSI chegou a ${Math.min(...rssi)} dBm. Abaixo de -75 a conexão fica instável.` });
  const [classe, qf] = maisComum(falhas);
  if (classe) p.push({ nivel: "atencao", texto: `Nuvem: a falha mais comum é "${classe}" (${qf} de ${Object.values(falhas).reduce((a, b) => a + b, 0)} registradas).` });
  const presas = logs.filter((l) => l.k === "rede_presa");
  if (presas.length) p.push({ nivel: "ruim", texto: `Rede presa: ${presas.length} requisição(ões) passaram de 20 s, na fase "${maisComum(contar(presas.map((l) => l.fase)))[0]}".` });
  const flash = logs.map((l) => l.flashLivre).filter(Boolean);
  if (flash.length && Math.min(...flash) < 64 * 1024) p.push({ nivel: "ruim", texto: `Armazenamento: só ${Math.round(Math.min(...flash) / 1024)} KB livres na flash.` });
  return p.length ? p : [{ nivel: "ok", texto: "Nada de anormal nos dados até agora. Deixe a placa rodando para juntar mais amostras." }];
}
