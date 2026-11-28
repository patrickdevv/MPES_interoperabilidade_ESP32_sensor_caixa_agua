# Monitor das caixas d'água do condomínio (BlackBoard Wisdom + Firebase)

Uma administradora de condomínios acompanha de longe o nível da caixa d'água de cada torre. Em cada caixa, uma RoboCore BlackBoard Wisdom (ESP32, MicroPython) mede o nível e o ambiente, avisa o zelador no local e grava tudo no Firebase. A administradora vê as torres em tempo real num dashboard web e manda comandos para a placa, que confirma cada um. As duas placas da dupla são a **torre-a** e a **torre-b**.

```
 placa (torre-a, torre-b) ──HTTPS, conta da placa──▶ Firebase (Authentication + Realtime Database)
        ▲                                                         │ tempo real
        └──────────── comandos (pendente → executado) ◀── dashboard web (login da administradora)
```

- Dashboard publicado: https://caixa-dagua-54c28.web.app
- Especificação (ideação, funcionalidades, interfaces, arquitetura, dados, riscos): [`docs/especificacao.md`](docs/especificacao.md)
- Tabela de testes: [`docs/testes.md`](docs/testes.md)
- Versões: [`CHANGELOG.md`](CHANGELOG.md) e as releases do repositório

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `firmware/src/app.py` | Firmware da placa (o `main.py` só importa o `app`, que vai compilado) |
| `firmware/src/apds9960.py`, `vibracao_som.py` | Drivers: luz, proximidade e gestos; vibração e ruído |
| `firmware/src/firebase.py` | Cliente do Firebase da placa (login, estado, histórico, eventos, limite, comandos) |
| `firmware/src/diagnostico.py` | Diagnóstico: rastro na RTC, log na flash, causa de cada reinício e métricas no Firebase |
| `firmware/monitorar_serial.py`, `firmware/baixar_log.sh` | No computador: grava a serial com hora (brownout, resets) e copia o log da flash |
| `firmware/src/config.example.py` | Modelo do `config.py` (Wi-Fi, hotspot, torre e conta da placa) |
| `firmware/gravar.sh` | Compila os módulos com `mpy-cross` e grava a placa |
| `dashboard/` | Sistema web: capa, login, painel em tempo real, dados, gráficos e comandos |
| `firebase/` | Regras de acesso do banco, teste das regras, simulador, emulador local e `baixar_diagnostico.py` |
| `docs/` | Especificação e tabela de testes |
| `testes/` | Testes automáticos das regras do firmware e do sistema web |

## Instalação

1. **MicroPython na placa** (uma vez): `esptool --port <porta> erase-flash` e `esptool --port <porta> --baud 460800 write-flash 0x1000 ESP32_GENERIC-v1.29.0.bin` (firmware oficial em micropython.org).
2. **Ferramentas no computador**: `pip install mpremote "mpy-cross==1.29.*"` (o `mpy-cross` precisa ser da mesma versão do MicroPython da placa).
3. **Firebase**: o projeto `caixa-dagua-54c28` já existe, com as regras de `firebase/database.rules.json` publicadas (ver [`firebase/README.md`](firebase/README.md)). Cada placa tem uma conta em Authentication, ligada à torre em `/acesso/placas`.

## Configuração

**Placa**: copie `firmware/src/config.example.py` para `firmware/src/config.py` (fica fora do Git) e preencha:

| Campo | O que é |
|---|---|
| `WIFI_SSID`, `WIFI_SENHA` | Wi-Fi do local (2,4 GHz) |
| `HOTSPOT_SSID`, `HOTSPOT_SENHA` | Contingência: hotspot do celular em 2,4 GHz (vazio = não usa) |
| `DISPOSITIVO_ID` | A torre da conta da placa (`torre-a` ou `torre-b`); outra torre é recusada pelas regras |
| `FIREBASE_API_KEY`, `FIREBASE_DB_URL` | Do app web do projeto (console, Configurações do projeto) |
| `PLACA_EMAIL`, `PLACA_SENHA` | A conta da placa no Authentication |

Gravar: `firmware/gravar.sh /dev/cu.usbserial-XXXX` (a porta é obrigatória; `mpremote connect list` mostra as placas). No macOS, abrir a porta serial reinicia a placa.

**Dashboard**: copie `dashboard/config.example.js` para `dashboard/config.js` com a configuração do app web. Publicar: `npx firebase-tools deploy --only hosting`. Testar sem as placas: `python3 firebase/emulador.py` e `python3 firebase/simular_torre.py torre-a` (só no emulador local; ver o topo de cada arquivo).

## Uso

### Na placa (zelador)

| Controle | Função |
|---|---|
| Slider | Nível da água (0 a 100%) |
| Botão: clique | Próxima tela (Nível, Ambiente, Bomba, Limite, Conexão, Alarmes, Diag) |
| Botão: segurar 1 s | Reconhece o alarme; na tela Limite, limite + 5; na tela Conexão, troca a rede |
| Gestos | Direita/esquerda: próxima/anterior; cima: reconhece o alarme; na tela Limite, cima/baixo ajustam o limite |
| Proximidade | Acende o display; ele apaga após 60 s sem ninguém e sem alarme pendente |
| Bar graph | Nível, 25% por LED |
| LED RGB | Apagado = normal; amarelo piscando = atenção (até limite + 25); vermelho piscando = alarme não reconhecido; vermelho fixo = reconhecido |
| Buzzer (D25) | 3 bipes ao entrar no crítico (buzzer externo no conector SERVO) |
| Relé (D33) | A "bomba", acionada pelo dashboard (módulo de relé no conector RELAY) |

Alarmes: nível no limite ou abaixo (limite de 10 a 60%, padrão 25%), tampa aberta (luz acima de 90% por 3 s) e possível vazamento (umidade acima de 85%). Cada um vira evento no Firebase, e o reconhecimento também.

**Rede**: na tela Conexão, segurar o botão alterna entre AUTO (Wi-Fi do local, e o hotspot se o local ficar 45 s sem internet), só o Wi-Fi do local ou só o hotspot. A escolha fica gravada na placa.

### No dashboard (administradora)

Login → Painel (torres em tempo real, online/offline, alerta ativo) e Dados (gráficos de nível, temperatura e umidade com filtro de 15 min, 1 h e 24 h, eventos e CSV). Comandos: limite, mensagem para o zelador, reconhecer alarme e bomba; cada um aparece como pendente até a placa confirmar como executado.

### O que a placa grava (`devices/{torre}/`)

| Caminho | Quando |
|---|---|
| `latest` (nível, limite, estado, faixa, temperatura, umidade, luz, proximidade, vibração, som, bomba, alarmes) e `status` (online, horário do servidor, versão, sinal) | a cada 5 s e ao mudar de estado (no máximo a cada 3 s) |
| `history` (nível, temperatura, umidade, luz, som, vibração) | a cada 30 s |
| `events` (nível, tampa, vazamento, vibração, ruído, bomba detectada; reconhecimento) | na hora |
| `commands/{id}` | a placa muda `pendente` para `executado` (ou `vencido`, se tiver mais de 10 min) |
| `config/limite` | quando o limite muda na placa ou pelo dashboard |

### Várias torres

Cada placa é uma torre (`torre-a`, `torre-b`) e entra no Firebase com a conta dela. Para uma torre nova, crie a conta da placa no Authentication, ligue o UID dela à torre em `/acesso/placas` pelo console ou pela CLI (formato em `firebase/acesso.example.json`) e grave a placa com um `config.py` cujo `DISPOSITIVO_ID` seja essa torre. O painel mostra a torre assim que ela entra no `/acesso`.

## Diagnóstico: por que a placa fica offline

A placa registra sozinha o que a derruba, separando **energia**, **Wi-Fi**, **memória**, **armazenamento** e **travamento** (detalhes no topo de `firmware/src/diagnostico.py`):

| Onde | O que guarda | Sobrevive a |
|---|---|---|
| RTC da placa (rastro) | A fase da rede agora (`PATCH / tls`, `dns ...`, `sem wifi`), o uptime, a memória, o sinal e o motivo de um reinício pedido | Watchdog, `machine.reset()` e pânico (some sem energia) |
| Flash (`diag.log`, `diag.1.log`, `erro.log`) | Uma linha JSON por evento e uma amostra por minuto, até 2 × 16 KB | Tudo, inclusive falta de energia |
| Firebase `devices/{torre}/diag`, `boots/`, `logs/` | O diagnóstico ao vivo (15 s), um registro por boot com a causa e o log | Vai junto do PATCH do estado, sem conexão a mais |

**A causa de cada reinício** (`boots/` e a aba Diagnóstico): `pwron` = a energia caiu ou houve brownout; `wdt` = travou, e o rastro diz em que fase; `soft` com motivo = a própria placa reiniciou (nuvem parada 2,5 min, exceção, thread de rede morta); `soft` sem motivo = pânico. O `foraS` diz quanto tempo ela ficou fora: segundos indicam brownout, e minutos indicam que alguém desligou.

**Eventos** (`logs/`): `boot`, `wifi_tentando`, `wifi_conectou` (tempo, RSSI, canal), `wifi_caiu` (o motivo do ESP-IDF: `sinal_sumiu`, `rede_nao_encontrada`, `senha_errada`...), `nuvem_caiu`/`nuvem_voltou`, `req_falha` (classe `memoria`, `dns`, `timeout`, `tls`, `conexao`..., com a memória na hora), `req_lenta`, `rede_presa` (requisição há mais de 20 s), `laco_parou` (o laço principal parado mais de 1,5 s), `excecao`, `reinicio` e `amostra` (a cada minuto: maior bloco livre para o TLS, heap, flash, RSSI, latência, laço, temperatura do chip).

Como investigar:

1. **Publicar as regras novas antes de gravar o firmware 1.1.0** (`npx firebase-tools deploy --only database`). Se a placa nova encontrar as regras antigas, ela manda o estado sem o diagnóstico (nunca fica offline por causa dele), e o diagnóstico só fica guardado na flash.
2. **Dashboard, aba Diagnóstico**: as pistas, os indicadores, o gráfico das amostras (memória, sinal, latência, laço, heap), os reinícios e o log da placa. O botão "Baixar JSON" leva tudo para analisar fora.
3. **No computador**: `EMAIL_ADMIN=... SENHA_ADMIN=... python3 firebase/baixar_diagnostico.py torre-a` baixa, salva em `logs/` (JSON e CSV) e imprime o resumo e as pistas.
4. **Energia**: `python3 firmware/monitorar_serial.py /dev/cu.usbserial-XXXX` grava a serial com a hora e marca `Brownout detector was triggered` e o motivo de cada reset da ROM, que o firmware não consegue separar de um desligamento. O USB também alimenta a placa: para testar a fonte de verdade, use um hub com fonte própria.
5. **Sem nuvem nenhuma**: `firmware/baixar_log.sh /dev/cu.usbserial-XXXX` copia o `diag.log` e o `erro.log` da flash, e `python3 firebase/baixar_diagnostico.py --arquivo logs/placa-.../diag.log` faz o resumo.
6. **Na placa**: a tela Diag mostra o boot e a causa, o uptime e as quedas do Wi-Fi, o maior bloco livre e o mínimo já visto, a flash, as falhas da nuvem e a fase da rede.

O módulo de diagnóstico ocupa um pouco da RAM (o código compilado, perto de 10 KB). Se a memória para o TLS piorar, o próprio diagnóstico mostra isso no `idfBloco`.

## Testes

Tabela de testes com as placas: [`docs/testes.md`](docs/testes.md). Testes automáticos, da raiz do repositório, sem a placa e sem tocar no banco real:

```bash
python3 -m unittest discover testes   # firmware: estado com histerese, bar graph, alarmes e diagnóstico
node --test                           # sistema web: estado, tampa e pistas do diagnóstico
python3 firebase/testar_regras.py     # regras de acesso do banco, com o emulador local de pé
```

O teste do firmware lê as regras direto do `firmware/src/app.py`. O das regras de acesso precisa do emulador (`npx firebase-tools emulators:start --only auth,database`), como explica o [`firebase/`](firebase/README.md).

## Limitações conhecidas

- **Conexão**: cada requisição HTTPS abre uma conexão TLS nova, que precisa de ~33 KB livres; a placa fica perto desse limite e às vezes falha (`MBEDTLS_ERR_*_ALLOC_FAILED`) ou trava numa chamada de rede. Ela se recupera sozinha (nova tentativa em 2 s, reconexão do Wi-Fi em 60 s, watchdog e reinício em até 2,5 min), mas nesse intervalo a torre aparece offline. O intervalo real entre atualizações fica entre 5 e 10 s.
- A rede do local estava lotada e sem internet utilizável; o hotspot do celular (2,4 GHz, sem desligamento automático) foi o mais estável.
- O som e a luz são relativos (sem dB nem lux). A direção dos gestos e os limiares de vibração, ruído e proximidade foram calibrados só por observação.
- O firmware é MicroPython, e não PlatformIO.
- O slider é o nível da água (decisão da dupla); o parâmetro ajustável na placa é o limite mínimo.

## Hardware usado (mapa oficial RoboCore)

| Componente | Pino |
|---|---|
| OLED SSD1306 128×64 | I2C SDA D21 / SCL D22 (0x3C) |
| Temperatura e umidade HTU21D | I2C 0x40 |
| Luz, proximidade e gestos APDS-9960 | I2C 0x39 |
| Acelerômetro MMA8452Q | I2C 0x1D |
| Potenciômetro deslizante | A39 (VN), leitura invertida |
| Sensor de som | A36 (VP) |
| Botão | D27 |
| Bar graph 25/50/75/100% | D13 / D4 / D16 / D17 |
| LED RGB | R D19 / G D23 / B D18 |
| Buzzer externo | D25 (conector SERVO) |
| Relé externo | D33 (conector RELAY) |

## Especificação e versões

| Versão | Sprint | Entrega |
|---|---|---|
| v0.1.0 | 0. Concepção | Especificação, arquitetura, plano de versões e repositório |
| v0.2.0 | 1. Dispositivo e interface local | Sensores, atuadores, telas, navegação e ajuste do limite, sem rede |
| v0.3.0 | 2. Conectividade e dados | Wi-Fi, reconexão, login, horário, estado atual e histórico no Firebase |
| v0.4.0 | 3. Dashboard | Login, tempo real, online e offline, gráficos com filtro |
| v1.0.0 | 4. Comandos, alarmes e fechamento | Comandos com confirmação, alarmes, eventos, testes e demonstração |

## Autores

- Lucas Falcão
- Patrick Iarrocheski

## Uso de IA

Usamos IA generativa para apoiar a ideação, a escrita da especificação e da documentação e o desenvolvimento do firmware e do dashboard. Todo o conteúdo foi revisado pela dupla, que responde por ele e sabe explicar cada parte.
