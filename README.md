# Sensor de Nível de Caixa d'Água (BlackBoard Wisdom)

Simulação de um sensor de nível de caixa d'água com a placa RoboCore BlackBoard Wisdom
(ESP32, MicroPython). O potenciômetro deslizante faz o papel do nível da água, e um dashboard
web mostra a caixa d'água animada em tempo real.

```
 [Placa ESP32] --HTTPS, conta da placa--> [Firebase: Authentication + Realtime Database] --tempo real--> [Dashboard]
```

## Rodando

Desde a v0.3.0, cada placa grava direto no Firebase (projeto `caixa-dagua-54c28`) com a conta
dela, em `devices/{torre}/`. Basta a placa estar num Wi-Fi de 2,4 GHz com internet: ela não
precisa de nenhum computador por perto. O formato dos dados e as regras de acesso estão na
[especificação](docs/especificacao.md) e em [`firebase/`](firebase/README.md).

| O que a placa grava | Quando |
|---|---|
| `latest` (nível, limite, estado, faixa, temperatura, umidade, luz, vibração, som, bomba e alarmes ativos) e `status` (online, horário do servidor, versão, sinal do Wi-Fi) | a cada 5 s e na hora em que o estado muda |
| `history` (nível, temperatura, umidade, luz, som, vibração) | a cada 30 s |
| `events` (`nivel_critico`, `nivel_alerta`, `normalizado`, `tampa_aberta`, `vazamento`, `bomba_ligada`, `vibracao`, `ruido`) | ao mudar de estado, quando um alarme aparece e nos picos de vibração e ruído |
| `config/limite` | quando o limite muda na placa |

A rede roda numa thread separada: sem internet, o LED, os bipes, o bar graph e o display
continuam, e o Wi-Fi reconecta sozinho. A tela Conexão do display mostra a rede, o sinal, se a
nuvem está ok e há quanto tempo foi o último envio.

### Várias torres
Cada placa é uma torre (`torre-a`, `torre-b`) e entra no Firebase com a conta dela. Para uma torre
nova, crie a conta da placa no Authentication, ligue o UID dela à torre em `/acesso/placas` pelo
console ou pela CLI (formato em `firebase/acesso.example.json`) e grave a placa com um `config.py`
cujo `DISPOSITIVO_ID` seja essa torre. O painel mostra a torre assim que ela entra no `/acesso`,
com o online ou offline e os alarmes de cada uma.

| Caminho | Conteúdo |
|---|---|
| `firmware/src/app.py` | Firmware da placa (o `main.py` só importa o `app`) |
| `firmware/src/apds9960.py`, `firmware/src/vibracao_som.py` | Drivers da luz, proximidade e gestos, e da vibração e do som |
| `firmware/gravar.sh` | Compila o firmware e grava na placa |
| `firmware/src/firebase.py` | Cliente do Firebase da placa (login, estado, histórico, eventos, comandos) |
| `firmware/src/config.example.py` | Modelo do `config.py` (Wi-Fi, torre e conta da placa no Firebase) |
| `firebase/` | Regras de acesso do banco, o teste delas, o emulador local e o simulador de torre |
| `dashboard/` | Sistema web da Nível (capa, login, Painel e Dados), publicado no Firebase Hosting |
| `testes/` | Testes das regras do firmware e do sistema web |

Com o limite padrão de 25%:

| Nível (slider) | Bar graph | LED RGB | Buzzer |
|---|---|---|---|
| 0–25%   | 25% (1 LED)  | pisca vermelho 1x/s | 3 bipes ao entrar na faixa |
| 26–50%  | 50% (2 LEDs) | pisca amarelo 1x/s (alerta) | — |
| 51–75%  | 75% (3 LEDs) | apagado | — |
| 76–100% | 100% (4 LEDs) | apagado | — |

Descendo, a faixa muda assim que o nível chega na divisa (25% já é crítico). Subindo, só muda
2 pontos acima dela (o crítico termina em 27%), para o ruído do ADC não ficar ligando e
desligando o alarme. A tela Nível do OLED mostra o %, o limite e `CRITICO` ou `ATENCAO`. Alarme
reconhecido (segurar o botão ou gesto para cima) deixa o LED vermelho fixo.

## Buzzer

A BlackBoard Wisdom **não tem buzzer embutido**. Os bipes saem por PWM (2 kHz) no **D25**, que é o
sinal do conector **SERVO** (GND / 5V / SIGNAL). Para ouvir, plugue um buzzer nesse conector:
SIGNAL → buzzer (+) e GND → buzzer (−). Para trocar o pino, ajuste `PINO_BUZZER` no `app.py`.

## Gravando na placa

```bash
pip install mpremote "mpy-cross==1.29.*"                    # só na primeira vez
cp firmware/src/config.example.py firmware/src/config.py   # Wi-Fi, torre e conta da placa no Firebase
firmware/gravar.sh                                          # ou firmware/gravar.sh /dev/cu.usbserial-XXXX
```

O `gravar.sh` compila os módulos em `.mpy` (compilar 30 KB na própria placa gasta a memória que o
TLS do Firebase precisa), instala o driver do display e copia tudo para a placa.

O `config.py` tem as senhas do Wi-Fi e da conta da placa e fica fora do Git. O
`DISPOSITIVO_ID` precisa ser a torre da conta (`torre-a` ou `torre-b`), senão as regras
recusam as gravações.

Porta serial no macOS: `/dev/cu.usbserial-*`. A saída serial registra cada mudança de faixa e
o estado da nuvem.

## Hardware usado (mapa oficial RoboCore)

| Componente | Pino |
|---|---|
| OLED SSD1306 128×64 | I2C SDA D21 / SCL D22 (0x3C) |
| Potenciômetro deslizante | A39 (VN) — leitura invertida (`INVERTER_SLIDER = True`) |
| Bar graph 25/50/75/100% | D13 / D4 / D16 / D17 |
| LED RGB | R D19 / G D23 / B D18 |
| Buzzer externo | D25 (conector SERVO) |
| Botão | D27 |
| Temperatura e umidade HTU21D | I2C 0x40 (umidade alta = possível vazamento) |
| Luz, proximidade e gestos APDS-9960 | I2C 0x39 (luz = tampa, proximidade acende o display, gestos navegam) |
| Acelerômetro MMA8452Q | I2C 0x1D (vibração da bomba) |
| Sensor de som | A36 (ruído relativo) |

## Testes

Da raiz do repositório, sem a placa e sem tocar no banco real:

```bash
python3 -m unittest discover testes   # firmware: estado com histerese, bar graph e alarmes
node --test                           # sistema web: estado e tampa
python3 firebase/testar_regras.py     # regras de acesso do banco, com o emulador local de pé
```

O teste do firmware lê as regras direto do `firmware/src/app.py`, sem a placa. O das regras de acesso precisa do emulador (`npx firebase-tools emulators:start --only auth,database`), como explica o [`firebase/`](firebase/README.md).

## Especificação e versões

O que a solução faz e não faz, as funcionalidades com critério de aceite, as interfaces, a arquitetura com o Firebase e o plano de versões estão na [especificação](docs/especificacao.md). Cada sprint termina numa tag e numa release, descritas no [CHANGELOG](CHANGELOG.md).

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
