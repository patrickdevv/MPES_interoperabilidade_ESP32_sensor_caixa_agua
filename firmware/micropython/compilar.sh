#!/usr/bin/env bash
# Compila o MicroPython v1.29.0 para ESP32 com o patch da caixa d'água (Docker, ESP-IDF v5.5.2).
# Uso: firmware/micropython/compilar.sh            -> gera firmware/micropython/firmware.bin
# Gravar:  esptool --port /dev/cu.usbserial-XXXX --baud 460800 write-flash 0x1000 firmware/micropython/firmware.bin
# (grava só o MicroPython; os arquivos da placa, como app.mpy e config.py, continuam lá)
set -euo pipefail
AQUI="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
git clone -q --depth 1 --branch v1.29.0 https://github.com/micropython/micropython.git "$TMP/mp"
(cd "$TMP/mp" && git apply "$AQUI/caixa-dagua.patch")
docker run --rm -v "$TMP/mp:/mp" -w /mp espressif/idf:v5.5.2 bash -lc \
  "make -C mpy-cross -j8 >/dev/null && cd ports/esp32 && make submodules BOARD=ESP32_GENERIC >/dev/null && make BOARD=ESP32_GENERIC -j8 | tail -3"
cp "$TMP/mp/ports/esp32/build-ESP32_GENERIC/firmware.bin" "$AQUI/firmware.bin"
echo "Pronto: $AQUI/firmware.bin"
