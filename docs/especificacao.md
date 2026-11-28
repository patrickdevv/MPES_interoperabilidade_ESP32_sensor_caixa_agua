# Monitor das caixas d'água do condomínio

Equipe: Lucas Falcão e Patrick Iarrocheski | 28/11/2026 | Versão do documento 0.1.0

## 1. Descrição

**Contexto.** Num condomínio com várias torres, cada torre tem uma caixa d'água no alto, abastecida por uma bomba de recalque a partir do reservatório de baixo. A administradora cuida de vários condomínios e não tem ninguém olhando as caixas.

**Problema.** A administradora só descobre que uma caixa secou quando os moradores reclamam da falta d'água. A tampa aberta (contaminação e foco de dengue), a bomba parada com a caixa baixa e o vazamento na casa de máquinas também passam sem ninguém ver.

**Usuários.** A gerente predial da administradora, que acompanha todas as torres de longe pelo dashboard, e o zelador, que está no condomínio e usa a placa na casa de máquinas.

**Solução.** Uma BlackBoard Wisdom em cada caixa d'água mede o nível, a tampa, a bomba e o ambiente, avisa o zelador no local e manda o estado para o Firebase. A administradora vê as torres em tempo real num dashboard web, recebe os alarmes e manda comandos para a placa (o limite mínimo, uma mensagem para o zelador e o reconhecimento do alarme). Na demonstração, as duas placas da dupla são a Torre A e a Torre B.

## 2. Ideação

Cada integrante propôs ideias, e cada uma recebeu de 1 a 5 em valor, em viabilidade nas 6 horas e em uso do hardware da placa.

| Ideia | Valor | Viabilidade | Uso do hardware | Total |
|---|---|---|---|---|
| Caixas d'água das torres de um condomínio | 5 | 4 | 5 | **14** |
| Transporte de carga sensível (vacinas) | 4 | 3 | 5 | 12 |
| Estação meteorológica com display local | 3 | 5 | 4 | 12 |
| Ocupação e eficiência de uma sala de aula | 4 | 4 | 3 | 11 |
| Nível do radiador dos carros de uma locadora | 4 | 2 | 3 | 9 |

**Por que a caixa d'água.** O problema é real, comum e fácil de explicar, e o usuário (a administradora) tem motivo claro para olhar de longe. Todos os sensores obrigatórios ganham uma função ligada ao problema (seção 5). O radiador da locadora, a primeira ideia, perdeu na viabilidade: a placa ficaria dentro do carro, sem Wi-Fi, e o nível do radiador pede um sensor que a placa não tem.

## 3. O que a solução faz

- Mede o nível da caixa, mostra no display e no bar graph e alarma abaixo do limite mínimo.
- Detecta a tampa aberta pela luz que entra na caixa.
- Percebe a bomba funcionando pela vibração e pelo ruído.
- Mede a temperatura e a umidade da casa de máquinas, e a umidade alta indica vazamento.
- Deixa o zelador navegar pelas telas com o botão e com gestos, ajustar o limite mínimo na tela Limite e reconhecer o alarme.
- Continua funcionando sem internet e reconecta sozinha.
- Manda o estado ao Firebase a cada 5 s e grava o histórico a cada 30 s.
- Mostra as torres no dashboard em tempo real, com online e offline, gráficos com filtro de período e o registro dos eventos.
- Recebe comandos do dashboard e confirma cada um.

## 4. O que a solução não faz

- Não mede a vazão nem o consumo de água em litros.
- Não liga a bomba de verdade. Bomba de rede elétrica não entra nesta atividade, e o relé, se usado, aciona só um LED ou uma carga de baixa tensão.
- Não mostra o som em decibéis, porque o microfone dá só um nível relativo, sem calibração.
- Não substitui a boia nem o automático da bomba, que continuam no condomínio.
- Não envia notificação por e-mail ou Telegram na versão obrigatória (fica entre os desejáveis).
- Não é um aplicativo de celular. O dashboard é uma página web.

## 5. Funcionalidades

Versões: v0.2.0 é a placa sozinha, v0.3.0 a nuvem, v0.4.0 o dashboard e v1.0.0 os comandos e alarmes.

| ID | Funcionalidade | Prioridade | Sensores e atuadores | Versão | Critério de aceite |
|---|---|---|---|---|---|
| F01 | Medir o nível da caixa | Obrigatória | Slider, que simula o nível | v0.2.0 | Com o slider de uma ponta à outra, o display vai de 0 a 100%, e a leitura muda em até 1 s |
| F02 | Mostrar o nível no bar graph | Obrigatória | Bar graph | v0.2.0 | Cada LED aceso vale 25% do nível. Com 60%, ficam 2 LEDs acesos |
| F03 | Ajustar o limite mínimo na placa | Obrigatória | Botão, gestos, display | v0.2.0 | Na tela Limite, o gesto para cima ou para baixo (ou segurar o botão) muda o limite de 5 em 5, de 10 a 60%, na tela em até 1 s, e o alarme passa a usar o limite novo |
| F04 | Indicar o estado no LED RGB | Obrigatória | LED RGB | v0.2.0 | Apagado é normal, amarelo piscando é atenção (nível até 25 pontos acima do limite) e vermelho piscando é crítico (nível no limite ou abaixo). Com o limite padrão de 25%, a atenção vai de 26 a 50% |
| F05 | Detectar a tampa aberta | Obrigatória | Luminosidade (APDS-9960) | v0.2.0 | Luz acima do limiar por 3 s gera o alarme "tampa aberta" |
| F06 | Perceber a bomba funcionando | Obrigatória | Acelerômetro (MMA8452Q), som | v0.2.0 | Vibração e ruído acima do limiar por 2 s mostram "bomba ligada" na tela. Picos viram eventos |
| F07 | Monitorar a casa de máquinas | Obrigatória | Temperatura e umidade (HTU21D) | v0.2.0 | Umidade acima de 85% gera o alarme "possível vazamento", e a tela de ambiente mostra temperatura e umidade |
| F08 | Navegar pelas telas | Obrigatória | Botão, gestos, display | v0.2.0 | Clique curto ou gesto para a direita vai à próxima tela, e gesto para a esquerda volta. A tela troca em até 300 ms, sem travar |
| F09 | Reconhecer o alarme na placa | Obrigatória | Botão, gestos | v0.2.0 | Clique longo (1 s) ou gesto para cima reconhece o alarme: o LED para de piscar e o evento fica marcado como reconhecido |
| F10 | Mostrar o Wi-Fi e a nuvem | Obrigatória | Display | v0.3.0 | A tela de conexão mostra o sinal do Wi-Fi, se a nuvem está ligada e há quantos segundos foi o último envio |
| F11 | Enviar o estado atual | Obrigatória | Wi-Fi | v0.3.0 | `latest` e `status` se atualizam no console do Firebase a cada 5 s |
| F12 | Gravar o histórico | Obrigatória | Wi-Fi | v0.3.0 | Uma leitura com data e hora entra em `history` a cada 30 s |
| F13 | Funcionar sem internet | Obrigatória | Todos | v0.3.0 | Com o Wi-Fi desligado, as telas, o LED e os alarmes continuam. Com o Wi-Fi de volta, a placa reconecta sozinha em até 30 s |
| F14 | Entrar no dashboard com login | Obrigatória | Dashboard | v0.4.0 | Sem login, o dashboard não mostra nada e o banco recusa a leitura |
| F15 | Ver as torres em tempo real | Obrigatória | Dashboard | v0.4.0 | O nível muda na tela sem recarregar a página, em até 5 s. A torre sem envio há mais de 15 s aparece como offline |
| F16 | Ver os gráficos do histórico | Obrigatória | Dashboard | v0.4.0 | Gráficos de nível, temperatura e umidade, com filtro de 15 min, 1 h e 24 h |
| F17 | Mandar comandos à placa | Obrigatória | Dashboard, display, LED RGB | v1.0.0 | O dashboard manda o limite mínimo, uma mensagem para o zelador (aparece no display) e o reconhecimento do alarme |
| F18 | Confirmar cada comando | Obrigatória | Dashboard | v1.0.0 | Cada comando aparece como pendente e passa a executado, com o horário, em até 10 s. Depois de reiniciar, a placa não repete um comando já executado |
| F19 | Registrar os alarmes como eventos | Obrigatória | Display, LED RGB, dashboard | v1.0.0 | Todo alarme aparece na placa e no dashboard em até 5 s e fica em `events` com data, tipo, valor e se foi reconhecido |
| F20 | Exportar o histórico em CSV | Desejável | Dashboard | v1.0.0 | Um botão baixa o período filtrado em CSV |
| F21 | Dashboard publicado na web | Desejável | Firebase Hosting | v1.0.0 | O dashboard abre por um endereço público, também no celular |
| F22 | Acionar a bomba pelo relé | Desejável | Relé | v1.0.0 | O comando "bomba" liga e desliga o relé, com um LED no lugar da bomba |
| F23 | Bipar no nível crítico | Desejável | Buzzer externo no conector do servo (D25) | v0.2.0 | Ao entrar no crítico, o buzzer dá 3 bipes, sem travar o laço |

| ID | Requisito não funcional | Versão | Critério de aceite |
|---|---|---|---|
| RNF01 | Interface local e alarmes sem internet, com reconexão automática | v0.3.0 | O mesmo da F13 |
| RNF02 | Botão sem travar | v0.2.0 | Nenhuma espera acima de 20 ms no laço principal. Toda tarefa periódica usa `time.ticks_ms()`, e o envio ao Firebase roda numa thread de rede (`_thread`) |
| RNF03 | Autenticação e regras de acesso | v0.3.0 | O banco começa bloqueado. A placa e a administradora entram com e-mail e senha, e as regras da seção 7 limitam o que cada uma lê e escreve |
| RNF04 | Credenciais fora do repositório | v0.1.0 | O `firmware/src/config.py` está no `.gitignore`, e só o `config.example.py`, com valores fictícios, vai para o Git |

## 6. Interfaces

### Local (a placa, para o zelador)

| Tela | O que mostra |
|---|---|
| 1. Nível | O nível em % grande, o limite mínimo e o estado (normal, atenção, alarme) |
| 2. Ambiente | Temperatura e umidade da casa de máquinas e a luz na caixa |
| 3. Bomba | Vibração e ruído relativos e se a bomba está ligada |
| 4. Limite | O limite mínimo em % grande e como mudá-lo |
| 5. Conexão | Sinal do Wi-Fi, nuvem ligada ou não, último envio e o nome da torre |
| 6. Alarmes | O alarme ativo e se foi reconhecido, e a última mensagem da administradora |

| Controle | Função |
|---|---|
| Botão | Clique curto vai à próxima tela. Clique longo (1 s) reconhece o alarme e, na tela Limite, soma 5 ao limite |
| Gestos | Direita avança, esquerda volta e para cima reconhece o alarme. Na tela Limite, para cima e para baixo mudam o limite de 5 em 5 |
| Slider | O nível da água, de 0 a 100% (simula o sensor de nível) |
| Proximidade | Acende o display quando alguém chega perto, e ele apaga depois de 60 s sem ninguém |
| Bar graph | O nível, 25% por LED |
| LED RGB | Apagado normal, amarelo piscando atenção, vermelho piscando alarme não reconhecido e vermelho fixo alarme reconhecido |
| Display | As seis telas e, por 10 s, a mensagem que chegar do dashboard |

### Remota (o dashboard, para a administradora)

```
+--------------------------------------------------------------+
| Condomínio Exemplo                          gerente@...  Sair |
+--------------------------------------------------------------+
| [Torre A]  ONLINE         | [Torre B]  OFFLINE (há 2 min)     |
|  Nível 72%  ▓▓▓▓▓▓▓░░░    |  Nível 18%  ▓▓░░░░░░░░  ALARME    |
|  Limite 30%  23 °C  61%   |  Limite 30%  24 °C  88%           |
+--------------------------------------------------------------+
| Torre A  [15 min] [1 h] [24 h]                 [Baixar CSV]  |
|  gráfico do nível   gráfico da temperatura   gráfico umidade |
+--------------------------------------------------------------+
| Comandos: limite [30] Enviar | mensagem [....] Enviar        |
|           Reconhecer alarme   | Bomba liga/desliga            |
| 09:41 limite 30%     executado 09:41:03                       |
+--------------------------------------------------------------+
| Eventos: 09:38 nível baixo 18% (reconhecido 09:40) ...       |
+--------------------------------------------------------------+
```

**Comandos.** `limite` (de 10 a 60%), `mensagem` (até 40 caracteres, aparece no display), `reconhecer` (reconhece o alarme ativo) e, como desejável, `bomba` (liga ou desliga o relé).

## 7. Arquitetura e dados

```mermaid
flowchart TB
  Z[Zelador] -- botão, gestos, slider --> P
  P -- display, LED RGB, bar graph --> Z
  P[BlackBoard Wisdom da torre<br>sensores, atuadores e regras locais] -- "estado a cada 5 s, histórico a cada 30 s, eventos na hora" --> F
  F -- "comandos e limites" --> P
  F[(Firebase<br>Authentication e Realtime Database)] -- tempo real --> D
  D -- comandos --> F
  D[Dashboard web<br>Firebase Hosting] --> A[Administradora]
```

**O firmware é MicroPython**, o que o professor aceitou em 28/11 no lugar do PlatformIO. **A placa conversa com o Firebase pela API REST** do Realtime Database, por HTTPS, com o módulo `firmware/src/firebase.py`. Ela entra com e-mail e senha na API do Authentication, recebe um token de 1 hora e o renova antes de vencer.

**O banco.**

```
devices/{torre}/
  status/    online, vistoPorUltimo (horário do servidor), versaoFirmware, rssi
  latest/    nivel, limite, luz, temperatura, umidade, vibracao, som, bombaLigada, estado, alarmes
  history/{pushId}/   ts (horário do servidor), nivel, temperatura, umidade, luz, som, vibracao
  events/{pushId}/    ts, tipo, valor, reconhecido, reconhecidoEm
  commands/{pushId}/  tipo, valor, criadoEm, criadoPor, estado (pendente ou executado), executadoEm
  config/    limite, atualizadoEm, origem (placa ou dashboard)
acesso/
  admins/{uid}: true
  placas/{uid}: "{torre}"
```

**Frequência.** O estado atual vai a cada 5 s (o máximo do requisito). O histórico vai a cada 30 s: o nível de uma caixa muda em minutos, e 30 s dão 2.880 pontos por torre por dia, uns 0,5 MB, bem dentro da cota gratuita de 1 GB. Os eventos vão na hora em que acontecem, para não perder um pico entre duas amostras.

**Online ou offline.** A placa grava `vistoPorUltimo` com o horário do próprio servidor. O dashboard considera offline a torre sem atualização há mais de 15 s (três envios perdidos), usando a diferença de relógio que o Firebase informa, e não o relógio do computador.

**Qual limite vale.** O mais recente. A placa e o dashboard gravam `config/limite` com `atualizadoEm` e `origem`. Na placa, o limite só muda quando o zelador o ajusta na tela Limite, então um limite vindo do dashboard vale até o próximo ajuste na placa.

**Comando sem repetição.** A placa só executa comando com `estado` pendente e marca executado logo depois, com o horário. Ao reiniciar ou reconectar, ela lê só os pendentes, e um comando pendente há mais de 10 minutos é descartado como vencido.

**As regras de acesso** (`firebase/database.rules.json`). Tudo exige login. A administradora (`acesso/admins`) lê tudo, cria comandos e muda a configuração. Cada placa (`acesso/placas`) lê e escreve só a própria torre, e nos comandos só muda o estado para executado. Ninguém escreve em `acesso` pelo app, só pelo console.

## 8. Riscos e plano B

| Risco | Plano B |
|---|---|
| A proximidade não mede bem a superfície da água | Aconteceu. Decisão da dupla em 28/11: o slider simula o nível, e a proximidade acende a tela quando o zelador chega perto |
| A rede da sala não deixa a placa conectar | Roteador do celular em 2,4 GHz |
| HTTPS deixa a placa lenta ou sem memória | Envios curtos e um por vez, fora do caminho do botão |
| Só uma placa funcionando | A segunda torre roda num simulador que manda o mesmo JSON |
| O tempo aperta | Cortar o visual e os desejáveis, mantendo o fluxo inteiro (sensor, nuvem, dashboard, comando e atuador). O que ficar de fora vai para o CHANGELOG |

## 9. Aprimoramentos futuros

- Sensor ultrassônico de nível para uma caixa de verdade, e o nível do radiador de uma frota de carros com o mesmo firmware.
- Relé e contator para comandar a bomba real, com a instalação feita por eletricista.
- Aviso por Telegram ou WhatsApp, com o Cloud Functions no plano pago ou por um serviço próprio.
- Estimativa do consumo e detecção de vazamento pelo consumo da madrugada.
- Configuração do Wi-Fi sem regravar o firmware e atualização pela rede (OTA).
- Vários condomínios por administradora, com acesso por condomínio.
