// Regras do sistema web que não dependem da tela. Da raiz do repositório: node --test
import { test } from "node:test";
import assert from "node:assert/strict";
import { estadoPorNivel, tampaAberta } from "../dashboard/regras.js";

test("estado: crítico até o limite, atenção até 25 pontos acima, normal depois", () => {
  assert.equal(estadoPorNivel(30, 30), "critico");
  assert.equal(estadoPorNivel(31, 30), "alerta");
  assert.equal(estadoPorNivel(55, 30), "alerta");
  assert.equal(estadoPorNivel(56, 30), "normal");
});

test("tampa: sala clara, sem o alarme da placa, não é tampa aberta", () => {
  // a placa só abre o alarme com luz acima de 90% por 3 s; o painel mostrava Aberta a partir de 50%
  assert.equal(tampaAberta({ nivel: 60, luz: 70 }), false);
});

test("tampa: aberta quando a placa manda o alarme", () => {
  assert.equal(tampaAberta({ nivel: 60, luz: 95, alarmes: ["tampa"] }), true);
  assert.equal(tampaAberta({ nivel: 60, alarmes: { 0: "nivel", 1: "tampa" } }), true); // o banco pode devolver a lista como objeto
});

test("tampa: sem leitura da placa, não dá para saber", () => {
  assert.equal(tampaAberta({}), null);
});

test("diagnóstico: causa do reinício", async () => {
  const { categoriaReinicio } = await import("../dashboard/regras.js");
  assert.equal(categoriaReinicio("pwron"), "energia");
  assert.equal(categoriaReinicio("wdt"), "travamento");
  assert.equal(categoriaReinicio("soft", "a placa reiniciou: nuvem parada 2,5 min"), "reinicio");
  assert.equal(categoriaReinicio("soft", "panico do sistema ou Ctrl-D (fase: ?)"), "panico");
});

test("diagnóstico: pistas de energia, memória e Wi-Fi", async () => {
  const { pistasDiagnostico } = await import("../dashboard/regras.js");
  const boots = [{ causa: "pwron", foraS: 8 }, { causa: "pwron", foraS: 12 }, { causa: "wdt", anterior: { f: "PATCH / tls" } }];
  const logs = [{ k: "amostra", idfBloco: 30 * 1024, rssi: -60 }, { k: "wifi_caiu", motivo: "sinal_sumiu" }, { k: "req_falha", classe: "memoria" }];
  const textos = pistasDiagnostico(boots, logs).map((p) => p.texto).join("\n");
  assert.match(textos, /Energia: 2 de 3/);
  assert.match(textos, /brownout/);
  assert.match(textos, /PATCH \/ tls/);
  assert.match(textos, /30 KB/);
  assert.match(textos, /sinal_sumiu/);
});

test("diagnóstico: sem dados, nada de anormal", async () => {
  const { pistasDiagnostico } = await import("../dashboard/regras.js");
  assert.equal(pistasDiagnostico()[0].nivel, "ok");
});
