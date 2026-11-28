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
| `latest` (nível, limite, estado, faixa, temperatura, umidade, luz) e `status` (online, horário do servidor, versão, sinal do Wi-Fi) | a cada 5 s e na hora em que o estado muda |
| `history` (nível, temperatura, umidade, luz) | a cada 30 s |
| `events` (`nivel_alerta`, `nivel_critico`, `normalizado`) | ao mudar de estado |

A rede roda numa thread separada: sem internet, o LED, os bipes, o bar graph e o display
continuam, e o Wi-Fi reconecta sozinho. O rodapé do display mostra `nuvem ok`, `sem nuvem`
ou `sem wi-fi`.

### Protótipo anterior: servidor local (até a v0.1.0)

O servidor Python e o dashboard abaixo eram a arquitetura antes do Firebase e saem do
repositório quando o dashboard do Firebase entrar (v0.4.0). O firmware atual não envia mais
para eles.

```bash
python3 servidor/servidor.py      # dashboard em http://localhost:8091
```

### Várias caixas
Cada placa é uma caixa d'água, identificada pelo `DISPOSITIVO_ID` do seu `config.py`
(ex.: `caixa-01`, `caixa-02`). Para adicionar outra, grave o mesmo `main.py` em outra placa com um
`config.py` de ID diferente; ela aparece no dashboard automaticamente na primeira leitura.
Cada caixa tem seu próprio status online/offline e alerta crítico.

### Dashboard
- Um cartão por caixa d'água, com ondas e bolhas; o nível acompanha o slider com animação.
- **Nível de alerta (26–50%)**: os mesmos efeitos do crítico, em amarelo (água amarela pulsando,
  faixa "NÍVEL DE ALERTA — 50%", luz na tampa, halo, tremor ao entrar), sem som.
- **Nível crítico (0–25%)**: água fica vermelha e pulsa, faixa "NÍVEL CRÍTICO" piscando, luz de
  alerta na tampa, caixa treme ao entrar no crítico, halo e vinheta vermelhos, torneira gotejando,
  bar graph virtual piscando, título da aba com ⚠. Botão "Som do alarme" toca 3 bipes no navegador.
- **Ambiente** em cada cartão (entre o status e a caixa): temperatura do HTU21D da placa (°C; ícone
  azul < 18 °C, verde < 28 °C, laranja < 35 °C, vermelho acima) e luminosidade do APDS-9960. A luz é
  um % **relativo** em escala logarítmica do canal "clear" do sensor (não é lux calibrado):
  < 35% escuro, < 60% pouca luz, < 85% iluminado, acima disso muito claro. A placa também envia o
  valor bruto (`luz_bruta`) e lê os dois sensores a cada 2 s.
- Contadores no topo (caixas, online, críticas), histórico dos últimos 10 minutos com uma linha
  por caixa e log de alertas indicando qual caixa entrou/saiu do nível crítico.

| Caminho | Conteúdo |
|---|---|
| `contrato/openapi.yaml` | Contrato da API (também em `/openapi.yaml`) |
| `servidor/servidor.py` | Servidor HTTP + SSE, só biblioteca padrão do Python |
| `servidor/dashboard.html` | Dashboard |
| `firmware/src/main.py` | Firmware da placa |
| `firmware/src/firebase.py` | Cliente do Firebase da placa (login, estado, histórico, eventos, comandos) |
| `firmware/src/config.example.py` | Modelo do `config.py` (Wi-Fi, torre e conta da placa no Firebase) |
| `firebase/` | Regras de acesso do banco e o teste delas |

| Nível (slider) | Bar graph | LED RGB | Buzzer |
|---|---|---|---|
| 0–25%   | 25% (1 LED)  | pisca vermelho 1x/s | 3 bipes ao entrar na faixa |
| 26–50%  | 50% (2 LEDs) | pisca amarelo 1x/s (alerta) | — |
| 51–75%  | 75% (3 LEDs) | apagado | — |
| 76–100% | 100% (4 LEDs) | apagado | — |

Descendo, a faixa muda assim que o nível chega na divisa (25% já é crítico). Subindo, só muda
2 pontos acima dela (o crítico termina em 27%), para o ruído do ADC não ficar ligando e
desligando o alarme. O OLED mostra o % e "NIVEL CRITICO!" (0–25%) ou "NIVEL DE ALERTA" (26–50%).

## Buzzer

A BlackBoard Wisdom **não tem buzzer embutido**. Os bipes saem por PWM (2 kHz) no **D25**, que é o
sinal do conector **SERVO** (GND / 5V / SIGNAL). Para ouvir, plugue um buzzer nesse conector:
SIGNAL → buzzer (+) e GND → buzzer (−). Para trocar o pino, ajuste `PINO_BUZZER` em `main.py`.

## Gravando na placa

```bash
mpremote mip install ssd1306          # só na primeira vez
cp firmware/src/config.example.py firmware/src/config.py   # Wi-Fi, torre e conta da placa no Firebase
cd firmware/src
mpremote fs cp config.py :config.py + fs cp firebase.py :firebase.py + fs cp main.py :main.py + reset
```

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
| Temperatura e umidade HTU21D | I2C 0x40 (usa só a temperatura) |
| Gestos/luz/proximidade APDS-9960 | I2C 0x39 (usa só a luz ambiente) |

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
