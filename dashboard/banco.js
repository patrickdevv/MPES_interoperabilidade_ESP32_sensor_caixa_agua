// O Firebase da Nível: login, as assinaturas em tempo real e os comandos. Carregado sob demanda pelo app.js,
// para a capa abrir sem baixar o Firebase.
import { initializeApp } from "https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js";
import {
  getAuth, onAuthStateChanged, signInWithEmailAndPassword, signOut, sendPasswordResetEmail, connectAuthEmulator,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js";
import {
  getDatabase, ref, onValue, query, orderByChild, startAt, limitToLast, push, serverTimestamp, connectDatabaseEmulator,
} from "https://www.gstatic.com/firebasejs/10.12.2/firebase-database.js";
import { firebaseConfig } from "./config.js";
import { estadoPorNivel } from "./regras.js";

const OFFLINE_MS = 15000; // três envios de 5 s perdidos
const COR_TORRE = ["#1D5CFF", "#8E6CF0", "#0FA3B1", "#F08A24", "#D6458F", "#5B6B80"];

export function iniciar({ local, aoUsuario, aoMudar }) {
  const app = initializeApp(firebaseConfig);
  const auth = getAuth(app);
  const db = getDatabase(app);
  // aberto no próprio computador, o sistema usa só o emulador do Firebase, com dados simulados (firebase/emulador.py)
  if (local) {
    connectAuthEmulator(auth, "http://127.0.0.1:9099", { disableWarnings: true });
    connectDatabaseEmulator(db, "127.0.0.1", 9000);
  }

  const caixas = new Map(); // torre -> { id, cor, latest, status, config, historico, historicoPronto, eventos, comandos, estado, el, parar[] }
  let desvio = 0, pararAcesso = null, acessoPronto = false, historico = null; // historico: o período em ms, quando a aba Dados pediu
  let diagAtivo = false; // o diagnóstico (diag, boots, logs) só desce quando a aba Diagnóstico abre

  onValue(ref(db, ".info/serverTimeOffset"), (s) => { desvio = s.val() || 0; });
  const agora = () => Date.now() + desvio;
  const online = (c) => !!c.status?.vistoPorUltimo && agora() - c.status.vistoPorUltimo < OFFLINE_MS;
  const limiteDe = (c) => Number(c.latest?.limite ?? c.config?.limite ?? 25);
  const nivelDe = (c) => Math.max(0, Math.min(100, Math.round(Number(c.latest?.nivel) || 0)));
  function estadoDe(c) {
    const e = String(c.latest?.estado || "").toLowerCase();
    return ["critico", "alerta", "normal"].includes(e) ? e : estadoPorNivel(nivelDe(c), limiteDe(c));
  }

  function assinarHistorico(c) {
    if (c.pararHist) c.pararHist();
    // só o período escolhido desce para o navegador
    const q = query(ref(db, `devices/${c.id}/history`), orderByChild("ts"), startAt(agora() - historico));
    c.pararHist = onValue(q, (s) => {
      c.historico = [];
      s.forEach((f) => { c.historico.push(f.val()); });
      c.historicoPronto = true;
      aoMudar();
    });
  }
  // o que o firmware/src/diagnostico.py manda: o diagnóstico ao vivo, os reinícios e o log da placa
  function assinarDiag(c) {
    const b = `devices/${c.id}`;
    const lista = (snap) => { const r = []; snap.forEach((f) => { r.push({ id: f.key, ...f.val() }); }); return r; };
    let faltam = 3;
    const pronto = () => { if (faltam > 0 && --faltam === 0) c.diagPronto = true; aoMudar(); };
    c.pararDiag = [
      onValue(ref(db, `${b}/diag`), (s) => { c.diag = s.val(); pronto(); }),
      onValue(query(ref(db, `${b}/boots`), orderByChild("ts"), limitToLast(30)), (s) => { c.boots = lista(s); pronto(); }),
      onValue(query(ref(db, `${b}/logs`), orderByChild("ts"), limitToLast(400)), (s) => { c.logs = lista(s); pronto(); }),
    ];
  }
  function assinar(t) {
    const c = { id: t, cor: COR_TORRE[caixas.size % COR_TORRE.length], latest: undefined, status: undefined, config: null,
      historico: [], historicoPronto: false, eventos: [], comandos: [], estado: null, parar: [] };
    caixas.set(t, c);
    const b = `devices/${t}`;
    const lista = (snap) => { const r = []; snap.forEach((f) => { r.push({ id: f.key, torre: t, ...f.val() }); }); return r; };
    c.parar.push(onValue(ref(db, `${b}/latest`), (s) => { c.latest = s.val(); aoMudar(); }));
    c.parar.push(onValue(ref(db, `${b}/status`), (s) => { c.status = s.val(); aoMudar(); }));
    c.parar.push(onValue(ref(db, `${b}/config`), (s) => { c.config = s.val(); aoMudar(); }));
    c.parar.push(onValue(query(ref(db, `${b}/events`), orderByChild("ts"), limitToLast(40)), (s) => { c.eventos = lista(s); aoMudar(); }));
    c.parar.push(onValue(query(ref(db, `${b}/commands`), orderByChild("criadoEm"), limitToLast(8)), (s) => { c.comandos = lista(s); aoMudar(); }));
    if (historico) assinarHistorico(c);
    if (diagAtivo) assinarDiag(c);
  }
  function remover(t, c) {
    c.parar.forEach((p) => p());
    if (c.pararHist) c.pararHist();
    c.pararDiag?.forEach((p) => p());
    c.el?.remove();
    caixas.delete(t);
  }
  function encerrar() {
    if (pararAcesso) pararAcesso();
    pararAcesso = null;
    acessoPronto = false;
    historico = null;
    diagAtivo = false;
    for (const [t, c] of caixas) remover(t, c);
  }

  onAuthStateChanged(auth, (u) => {
    if (u && !pararAcesso) {
      pararAcesso = onValue(ref(db, "acesso/placas"), (s) => {
        const torres = [...new Set(Object.values(s.val() || {}))].sort();
        for (const t of torres) if (!caixas.has(t)) assinar(t);
        for (const [t, c] of caixas) if (!torres.includes(t)) remover(t, c);
        acessoPronto = true;
        aoMudar();
      }, () => { acessoPronto = true; aoMudar({ semAcesso: true }); });
    }
    if (!u) encerrar();
    aoUsuario(u);
  });

  return {
    caixas, agora, online, limiteDe, nivelDe, estadoDe,
    get acessoPronto() { return acessoPronto; },
    entrar: (email, senha) => signInWithEmailAndPassword(auth, email, senha),
    esqueci: (email) => sendPasswordResetEmail(auth, email),
    sair: () => signOut(auth),
    // o histórico só é assinado quando a aba Dados abre, e de novo quando o período muda
    historico(periodoMs) {
      if (historico === periodoMs) return;
      historico = periodoMs;
      for (const c of caixas.values()) { c.historicoPronto = false; assinarHistorico(c); }
    },
    diagnostico() {
      if (diagAtivo) return;
      diagAtivo = true;
      for (const c of caixas.values()) assinarDiag(c);
    },
    renovarHistorico() { if (historico) for (const c of caixas.values()) assinarHistorico(c); },
    comando: (torre, tipo, valor, email) =>
      push(ref(db, `devices/${torre}/commands`), { tipo, valor, criadoEm: serverTimestamp(), criadoPor: email, estado: "pendente" }),
  };
}
