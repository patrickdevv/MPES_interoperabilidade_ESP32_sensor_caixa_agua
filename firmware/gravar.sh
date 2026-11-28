#!/usr/bin/env bash
# Compila o firmware (mpy-cross, mesma versão do MicroPython da placa) e grava na placa.
# Uso:  firmware/gravar.sh [porta]        ex.: firmware/gravar.sh /dev/cu.usbserial-2130
# Requisitos: pip install mpremote "mpy-cross==1.29.*"   e   firmware/src/config.py preenchido.
#
# Por que compilar: a placa sempre executa o main.py como fonte, e ele só importa o app.
# Compilar ~30 KB de código na própria placa gasta a memória que o TLS do Firebase precisa
# depois (ENOMEM); com os .mpy prontos, a placa só carrega o código.
set -euo pipefail
cd "$(dirname "$0")/src"
# a porta é obrigatória: com "auto", o mpremote escolhe sozinho uma placa conectada, e uma
# placa pode acabar gravada com o config.py da outra torre
PORTA="${1:-}"
[ -n "$PORTA" ] || { echo "Informe a porta: firmware/gravar.sh /dev/cu.usbserial-XXXX (lista: mpremote connect list)"; exit 1; }
MODULOS=(app apds9960 vibracao_som firebase diagnostico)

[ -f config.py ] || { echo "Falta firmware/src/config.py (copie de config.example.py)"; exit 1; }
mkdir -p ../build
for m in "${MODULOS[@]}"; do mpy-cross -o "../build/$m.mpy" "$m.py"; done

# remove versões .py antigas desses módulos na placa (o import poderia preferir o fonte)
mpremote connect "$PORTA" exec "import os
for f in ('app.py', 'apds9960.py', 'vibracao_som.py', 'firebase.py', 'diagnostico.py'):
    try:
        os.remove(f)
    except OSError:
        pass"

ARGS=(connect "$PORTA" mip install ssd1306 + fs cp config.py :config.py + fs cp main.py :main.py)
for m in "${MODULOS[@]}"; do ARGS+=(+ fs cp "../build/$m.mpy" ":$m.mpy"); done
ARGS+=(+ reset)
mpremote "${ARGS[@]}"
echo "Gravado. Saída serial: mpremote connect $PORTA repl"
