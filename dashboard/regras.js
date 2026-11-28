// Regras do sistema web que não dependem da tela, com teste em testes/dashboard.test.mjs.

// a mesma regra da placa: crítico até o limite, atenção até 25 pontos acima dele
export const estadoPorNivel = (nivel, limite) => (nivel <= limite ? "critico" : nivel <= limite + 25 ? "alerta" : "normal");

// quem decide a tampa é a placa (luz acima de 90% por 3 s), que manda "tampa" na lista de alarmes.
// A lista some do banco quando está vazia, e pode voltar como objeto {0: ..., 1: ...}
export const tampaAberta = (latest) => (latest?.nivel == null ? null : Object.values(latest.alarmes || {}).includes("tampa"));
