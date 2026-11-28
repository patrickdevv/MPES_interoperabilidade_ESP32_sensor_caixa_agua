#!/usr/bin/env bash
# Copia pelo USB o que o diagnóstico guardou na flash da placa: diag.log e diag.1.log (eventos
# e uma amostra por minuto, em JSON por linha), erro.log / erro.log.ant (exceções) e diag.cnt
# (número do boot). Serve quando a placa não consegue subir nada ao Firebase.
# Uso:  firmware/baixar_log.sh /dev/cu.usbserial-XXXX [pasta]
# No macOS, abrir a porta serial reinicia a placa (o log anterior continua na flash).
set -euo pipefail
PORTA="${1:-}"
[ -n "$PORTA" ] || { echo "Informe a porta: firmware/baixar_log.sh /dev/cu.usbserial-XXXX [pasta]"; exit 1; }
DESTINO="${2:-logs/placa-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$DESTINO"
for f in diag.log diag.1.log erro.log erro.log.ant diag.cnt; do
  if mpremote connect "$PORTA" fs cp ":$f" "$DESTINO/$f" >/dev/null 2>&1; then
    echo "ok  $f"
  else
    echo "--  $f (não existe na placa)"
  fi
done
echo "Salvo em $DESTINO. Resumo: python3 firebase/baixar_diagnostico.py --arquivo $DESTINO/diag.log"
