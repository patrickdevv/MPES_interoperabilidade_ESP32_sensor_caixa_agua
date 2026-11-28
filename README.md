# Monitor das caixas d'água do condomínio (BlackBoard Wisdom + Firebase)

Uma administradora de condomínios acompanha de longe o nível da caixa d'água de cada torre. Em cada caixa, uma RoboCore BlackBoard Wisdom (ESP32, MicroPython) mede o nível e o ambiente, avisa o zelador no local e grava tudo no Firebase. A administradora vê as torres em tempo real num dashboard web e manda comandos para a placa, que confirma cada um. As duas placas da dupla são a **torre-a** e a **torre-b**.

- Especificação (ideação, funcionalidades, interfaces, arquitetura, dados, riscos): [`docs/especificacao.md`](docs/especificacao.md)
- Tabela de testes: [`docs/testes.md`](docs/testes.md)
- Versões: [`CHANGELOG.md`](CHANGELOG.md) e as [releases do repositório](https://github.com/patrickdevv/MPES_interoperabilidade_ESP32_sensor_caixa_agua/releases)

## Acesse

| O quê | Endereço |
|---|---|
| Landing page (pública): a história da Nível, como funciona, o vídeo de apresentação e a especificação em PDF | https://caixa-dagua-54c28.web.app/#/ |
| Aplicação (login da administradora): Painel em tempo real, Dados, gráficos e comandos | https://caixa-dagua-54c28.web.app/#/entrar |

Na aplicação, os dados só aparecem para uma conta de administradora cadastrada em `/acesso/admins`; as regras do banco recusam as outras contas. O site também pode ser instalado como app: na landing page, o botão "Instalar app" aparece quando o navegador oferece a instalação.

## Arquitetura

### Visão geral

![Visão geral: a placa envia um PATCH a cada 5 s ao Realtime Database e busca os comandos pendentes; o dashboard lê o banco em tempo real e cria comandos; o Hosting serve o dashboard](docs/arquitetura/visao-geral.svg)

A placa não recebe conexões: ela só faz requisições. A cada 5 s, a thread de rede manda um PATCH com o estado e com o que estiver na fila: eventos, o ponto do histórico a cada 30 s, o limite e os reconhecimentos. Entre um envio e outro, ela busca os comandos pendentes. O dashboard nunca fala com a placa; os dois se encontram no banco. As regras de acesso deixam cada placa gravar só a própria torre.

### O caminho de um comando

![Sequência de um comando: o dashboard cria como pendente, a placa busca, executa e grava executado, e o dashboard vê a confirmação em tempo real](docs/arquitetura/comando.svg)

Um comando é um registro em `commands/{id}` que muda de estado. A placa só lê os pendentes, então um comando não se repete depois de um reinício, e um pendente com mais de 10 min é marcado como `vencido` sem ser executado. Os outros comandos seguem o mesmo caminho: `limite` (aplica e grava `config/limite`), `mensagem` (10 s no display) e `reconhecer` (alarmes ativos).

### Por que o MicroPython é recompilado

![Maior bloco livre da memória do sistema: 22 a 23 KB no MicroPython oficial, abaixo dos ~33 KB que o TLS precisa; 48 KB no recompilado](docs/arquitetura/memoria.svg)

Cada envio abre uma conexão HTTPS nova, e o TLS precisa de cerca de 33 KB contínuos na memória do sistema. No MicroPython oficial, o heap do Python crescia sobre essa memória e a placa caía da nuvem. O patch em [`firmware/micropython/`](firmware/micropython/README.md) só deixa o heap crescer se sobrarem 48 KB, e os buffers do TLS passam a ser alocados sob demanda.

Os detalhes do banco (caminhos, frequências, quem grava o quê e as regras) estão na seção 7 da [especificação](docs/especificacao.md).

## Estrutura

| Caminho | Conteúdo |
|---|---|
| `firmware/src/app.py` | Firmware da placa (o `main.py` só importa o `app`, que vai compilado) |
| `firmware/src/apds9960.py`, `vibracao_som.py` | Drivers: luz, proximidade e gestos; vibração e ruído |
| `firmware/src/firebase.py` | Cliente do Firebase da placa (login, estado, histórico, eventos, limite, comandos) |
| `firmware/src/config.example.py` | Modelo do `config.py` (Wi-Fi, hotspot, torre e conta da placa) |
| `firmware/gravar.sh` | Compila os módulos com `mpy-cross` e grava a placa |
| `firmware/micropython/` | MicroPython v1.29.0 recompilado (`firmware.bin`), o patch e o script que o recompila |
| `dashboard/` | Sistema web: landing page, login, painel em tempo real, dados, gráficos e comandos (PWA) |
| `dashboard/docs/` | Especificação em PDF e vídeo de apresentação, servidos pela landing page |
| `firebase/` | Regras de acesso do banco, teste das regras, simulador e emulador local |
| `firebase.json` | Configuração do Hosting e do banco para o `firebase-tools` |
| `docs/` | Especificação, tabela de testes e os diagramas de arquitetura (`docs/arquitetura/`) |
| `testes/` | Testes automáticos das regras do firmware e do sistema web |

## Instalação

1. **MicroPython na placa** (uma vez): `esptool --port <porta> --baud 460800 write-flash 0x1000 firmware/micropython/firmware.bin`. É o MicroPython v1.29.0 **recompilado** para o TLS caber na memória (ver [`firmware/micropython/`](firmware/micropython/README.md); recompile com `firmware/micropython/compilar.sh`). Com o MicroPython oficial a placa cai do Firebase por falta de memória.
2. **Ferramentas no computador**: `pip install mpremote "mpy-cross==1.29.*"` (o `mpy-cross` precisa ser da mesma versão do MicroPython da placa).
3. **Firebase**: o projeto `caixa-dagua-54c28` já existe, com as regras de `firebase/database.rules.json` publicadas (ver [`firebase/README.md`](firebase/README.md)). Cada placa tem uma conta em Authentication, ligada à torre em `/acesso/placas`.

## Configuração

**Placa**: copie `firmware/src/config.example.py` para `firmware/src/config.py` (fica fora do Git) e preencha:

| Campo | O que é |
|---|---|
| `WIFI_SSID`, `WIFI_SENHA` | Wi-Fi do local (2,4 GHz) |
| `HOTSPOT_SSID`, `HOTSPOT_SENHA` | Contingência: hotspot do celular em 2,4 GHz (vazio = não usa) |
| `WIFI_REDES` | Ordem de prioridade das redes no modo AUTO (por padrão, o Wi-Fi do local e depois o hotspot) |
| `DISPOSITIVO_ID` | A torre da conta da placa (`torre-a` ou `torre-b`); outra torre é recusada pelas regras |
| `INVERTER_SLIDER` | `True` quando a leitura do slider cresce no sentido contrário (é o caso das nossas placas) |
| `FIREBASE_API_KEY`, `FIREBASE_DB_URL` | Do app web do projeto (console, Configurações do projeto) |
| `PLACA_EMAIL`, `PLACA_SENHA` | A conta da placa no Authentication |

Gravar: `firmware/gravar.sh /dev/cu.usbserial-XXXX` (a porta é obrigatória; `mpremote connect list` mostra as placas). No macOS, abrir a porta serial reinicia a placa.

**Dashboard**: copie `dashboard/config.example.js` para `dashboard/config.js` com a configuração do app web. Publicar: `npx firebase-tools deploy --only hosting`. Testar sem as placas: `python3 firebase/emulador.py` e `python3 firebase/simular_torre.py torre-a` (só no emulador local; ver o topo de cada arquivo).

## Uso

### Na placa (zelador)

| Controle | Função |
|---|---|
| Slider | Nível da água (0 a 100%) |
| Botão: clique | Próxima tela (Nível, Ambiente, Bomba, Limite, Conexão, Alarmes) |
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

Login em https://caixa-dagua-54c28.web.app/#/entrar → Painel (torres em tempo real, online/offline, alerta ativo) e Dados (gráficos de nível, temperatura e umidade com filtro de 15 min, 1 h e 24 h, eventos e CSV). Comandos: limite, mensagem para o zelador, reconhecer alarme e bomba; cada um aparece como pendente até a placa confirmar como executado.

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

## Testes

Tabela de testes com as placas: [`docs/testes.md`](docs/testes.md). Testes automáticos, da raiz do repositório, sem a placa e sem tocar no banco real:

```bash
python3 -m unittest discover testes   # firmware: estado com histerese, bar graph e alarmes
node --test                           # sistema web: estado e tampa
python3 firebase/testar_regras.py     # regras de acesso do banco, com o emulador local de pé
```

O teste do firmware lê as regras direto do `firmware/src/app.py`. O das regras de acesso precisa do emulador (`npx firebase-tools emulators:start --only auth,database`), como explica o [`firebase/`](firebase/README.md).

## Limitações conhecidas

- **Conexão**: cada requisição HTTPS abre uma conexão TLS nova, que precisa de ~33 KB livres num bloco só. Com o MicroPython oficial isso faltava e a placa caía da nuvem; com o recompilado (`firmware/micropython/`), sobram 48 KB. Em compensação, o heap do Python fica com 4–5 KB livres. A placa envia tudo numa requisição a cada 5 s e ainda se recupera sozinha de falhas (nova tentativa em 2 s, reconexão em 60 s, watchdog).
- A rede do local estava lotada e sem internet utilizável; o hotspot do celular (2,4 GHz, sem desligamento automático) foi o mais estável.
- Os comandos do dashboard (RF08, RF09) ainda precisam ser confirmados com as placas; o simulador já os executa (ver [`docs/testes.md`](docs/testes.md)).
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
