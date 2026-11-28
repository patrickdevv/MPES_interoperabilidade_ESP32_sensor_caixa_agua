# Tabela de testes

Testes feitos em 28/11/2026 com as duas placas (torre-a e torre-b), o Firebase `caixa-dagua-54c28` e o dashboard publicado. "A confirmar" marca o que ainda não foi verificado com a placa e precisa ser testado antes da demonstração.

## Requisitos obrigatórios

| Requisito | Procedimento | Resultado esperado | Resultado obtido |
|---|---|---|---|
| RF01 · sensores e atuadores | Ler cada sensor pela placa (I2C e ADC) e acionar cada atuador | Todos respondem | ✅ I2C encontra 0x1D (acelerômetro), 0x39 (APDS-9960), 0x3C (OLED) e 0x40 (HTU21D); temperatura ~26,7 °C, umidade ~50%, luz, proximidade, aceleração (~1 g em repouso) e som lidos; bar graph, LED RGB, buzzer (D25) e relé (D33, 5 ciclos com módulo de relé) acionados |
| RF02 · telas e navegação | Clicar o botão e fazer gestos direita/esquerda | Navega pelas 6 telas, incluindo Wi-Fi e nuvem na tela Conexão | ✅ botão navega; ✅ gestos detectados pelo sensor (`Gesto: baixo`, `Gesto: direita`); a confirmar: direção de cada gesto |
| RF03 · parâmetro na placa | Na tela Limite, segurar o botão / gesto cima-baixo | Limite muda de 5 em 5 (10 a 60%) e é gravado em `config/limite` com origem `placa` | ✅ pelo botão; a confirmar: pelo gesto |
| RF04 · estado a cada 5 s | Medir o intervalo entre atualizações de `status/vistoPorUltimo` por 90 s | ≤ 5 s | ⚠️ intervalo mediano de 5,3 a 9 s; com a placa sozinha, nenhum intervalo acima de 15 s. Envio a cada 5 s, mas cada requisição HTTPS leva 1 a 3 s |
| RF05 · histórico com data e hora | Ler `history` depois de alguns minutos | Um ponto a cada 30 s com `ts` do servidor | ✅ pontos a cada ~30 s com nível, temperatura, umidade, luz, som e vibração |
| RF06 · tempo real e online/offline | Mover o slider e desligar a placa | O dashboard muda sem recarregar; torre offline após 15 s sem envio | ✅ (dashboard do PR #3/#6 e placa enviando) |
| RF07 · gráficos com filtro | Abrir Dados e trocar o período | Nível, temperatura e umidade com 15 min, 1 h e 24 h | ✅ (dashboard, v0.4.0) |
| RF08 · três comandos | Pelo dashboard: limite, mensagem, reconhecer e bomba | A placa executa | a confirmar com as placas (o simulador executa; um comando antigo foi marcado `vencido` pela placa, como previsto) |
| RF09 · confirmação | Ver o comando no dashboard | `pendente` → `executado` com horário em até 10 s | a confirmar com as placas |
| RF10 · alarme nas duas interfaces + evento | Descer o slider até o limite | LED vermelho piscando, bipes, "NIVEL CRITICO", alerta no dashboard e evento `nivel_critico` | ✅ evento `nivel_critico` gravado e LED/display na placa; reconhecimento pelo botão grava `reconhecido` |
| RNF01 · sem internet | Derrubar o Wi-Fi | Interface local e alarmes continuam; reconecta sozinha | ✅ a interface local segue sem rede; reconexão e troca para o hotspot observadas; recuperação automática em até 2,5 min |
| RNF02 · botão sem travar | Usar o botão enquanto a placa envia | Sem travamento perceptível | ⚠️ a rede roda numa thread, mas às vezes uma chamada de rede trava e segura o interpretador; o watchdog reinicia a placa em 60 s |
| RNF03 · autenticação e regras | `firebase/testar_regras.py`; gravação com a conta errada | Login exigido; cada placa só grava a própria torre | ✅ 21 de 21 permissões e negações (PR #2); `config` inválido recusado com 401. Com o diagnóstico são 25 casos (a rodar no emulador) |
| RNF04 · credenciais fora do Git | `git grep` pelas senhas | Nenhuma no repositório | ✅ só o `config.example.py`; o `config.py` está no `.gitignore` |

## Diagnóstico (firmware 1.1.0)

| Teste | Procedimento | Resultado esperado | Resultado obtido |
|---|---|---|---|
| Causa do reinício: energia | Tirar o USB e ligar de novo | `boots/` com causa `pwron` e `foraS` igual ao tempo desligada | a confirmar |
| Causa do reinício: travamento | No REPL, travar o laço por 60 s | `boots/` com causa `wdt` e a fase no `anterior` | a confirmar |
| Causa do reinício: nuvem parada | Desligar a internet do roteador com o Wi-Fi ligado por 2,5 min | `reinicio` no log; boot `soft` com o motivo "nuvem parada 2,5 min" | a confirmar |
| Wi-Fi caiu | Desligar o roteador | `wifi_caiu` com `motivo` (`sinal_sumiu` ou `a_placa_saiu`) e `wifi_conectou` com o tempo ao voltar | a confirmar |
| Brownout | Placa e relé no mesmo hub com o `monitorar_serial.py` rodando | "Brownout detector was triggered" marcado no resumo | a confirmar |
| Log sem nuvem | Rodar sem internet, depois `firmware/baixar_log.sh` | `diag.log` com os eventos e as amostras do período | a confirmar |
| Regras antigas | Firmware 1.1.0 com as regras antigas publicadas | A torre segue online, sem o diagnóstico ("Diagnostico recusado" na serial) | coberto pelo teste automático |

## Testes de robustez feitos durante o desenvolvimento

| Teste | Resultado |
|---|---|
| Duas placas usando o mesmo nome de torre | Regras recusam a conta errada; placas antigas (de outras equipes) bloqueadas |
| Rede do local lotada (`Association refused`) e sem internet útil | A placa troca para o hotspot (modo AUTO) ou usa o modo fixo escolhido na tela Conexão |
| Falta de memória no TLS (`ENOMEM`, `MBEDTLS_ERR_*_ALLOC_FAILED`) | Reduzida (pilha da thread em 12 KB, firmware compilado, coleta de lixo, menos requisições); a placa tenta de novo em 2 s |
| Queda de tensão (brownout) com duas placas e o relé no mesmo hub USB | Potência do Wi-Fi reduzida para 13 dBm; recomendado alimentar cada placa numa fonte própria |
| Chamada de rede travada | Watchdog de hardware (60 s) e reinício após 2,5 min sem envio |
