# Sensor de Nível de Caixa d'Água (BlackBoard Wisdom)

Simulação de um sensor de nível de caixa d'água com a placa RoboCore BlackBoard Wisdom
(ESP32, MicroPython). O potenciômetro deslizante faz o papel do nível da água, e um dashboard
web mostra a caixa d'água animada em tempo real.

```
 [Placa ESP32] --POST /api/leituras--> [servidor.py + SQLite] --SSE /api/stream--> [Dashboard]
```

## Rodando

```bash
python3 servidor/servidor.py      # dashboard em http://localhost:8091 (ou http://<IP do computador>:8091)
```

A placa envia cada mudança de nível (no máximo 4 por segundo) e um sinal de vida a cada 5 s.
O dashboard marca o sensor como **offline** após 15 s sem dados. Sem rede, a placa continua
funcionando localmente (bar graph, LED e bipes).

### Várias caixas
Cada placa é uma caixa d'água, identificada pelo `DISPOSITIVO_ID` do seu `config.py`
(ex.: `caixa-01`, `caixa-02`). Para adicionar outra, grave o mesmo `main.py` em outra placa com um
`config.py` de ID diferente; ela aparece no dashboard automaticamente na primeira leitura.
Cada caixa tem seu próprio status online/offline e alerta crítico.

### Dashboard
- Um cartão por caixa d'água, com ondas e bolhas; o nível acompanha o slider com animação.
- **Nível crítico (25%)**: água fica vermelha e pulsa, faixa "NÍVEL CRÍTICO" piscando, luz de
  alerta na tampa, caixa treme ao entrar no crítico, halo e vinheta vermelhos, torneira gotejando,
  bar graph virtual piscando, título da aba com ⚠. Botão "Som do alarme" toca 3 bipes no navegador.
- Contadores no topo (caixas, online, críticas), histórico dos últimos 10 minutos com uma linha
  por caixa e log de alertas indicando qual caixa entrou/saiu do nível crítico.

| Caminho | Conteúdo |
|---|---|
| `contrato/openapi.yaml` | Contrato da API (também em `/openapi.yaml`) |
| `servidor/servidor.py` | Servidor HTTP + SSE, só biblioteca padrão do Python |
| `servidor/dashboard.html` | Dashboard |
| `firmware/src/main.py` | Firmware da placa |
| `firmware/src/config.example.py` | Modelo do `config.py` (Wi-Fi, URL do servidor) |

| Nível (slider) | Bar graph | LED RGB | Buzzer |
|---|---|---|---|
| 0–37%   | 25% (1 LED)  | pisca vermelho 1x/s | 3 bipes ao entrar na faixa |
| 38–62%  | 50% (2 LEDs) | apagado | — |
| 63–87%  | 75% (3 LEDs) | apagado | — |
| 88–100% | 100% (4 LEDs) | apagado | — |

As faixas usam arredondamento para o quarto mais próximo, com histerese de 3% nas fronteiras
(o alerta não fica disparando com o ruído do ADC). O OLED mostra o % e "NIVEL CRITICO!" em 25%.

## Buzzer

A BlackBoard Wisdom **não tem buzzer embutido**. Os bipes saem por PWM (2 kHz) no **D25**, que é o
sinal do conector **SERVO** (GND / 5V / SIGNAL). Para ouvir, plugue um buzzer nesse conector:
SIGNAL → buzzer (+) e GND → buzzer (−). Para trocar o pino, ajuste `PINO_BUZZER` em `main.py`.

## Gravando na placa

```bash
mpremote mip install ssd1306          # só na primeira vez
cp firmware/src/config.example.py firmware/src/config.py   # e edite Wi-Fi / IP do servidor
mpremote fs cp firmware/src/config.py :config.py + fs cp firmware/src/main.py :main.py + reset
```

Porta serial no macOS: `/dev/cu.usbserial-*`. A saída serial registra cada mudança de faixa.

## Hardware usado (mapa oficial RoboCore)

| Componente | Pino |
|---|---|
| OLED SSD1306 128×64 | I2C SDA D21 / SCL D22 (0x3C) |
| Potenciômetro deslizante | A39 (VN) — leitura invertida (`INVERTER_SLIDER = True`) |
| Bar graph 25/50/75/100% | D13 / D4 / D16 / D17 |
| LED RGB | R D19 / G D23 / B D18 |
| Buzzer externo | D25 (conector SERVO) |
