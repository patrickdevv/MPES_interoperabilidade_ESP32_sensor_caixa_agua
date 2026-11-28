# MicroPython recompilado para o TLS caber na memória

O MicroPython padrão no ESP32 deixa o heap do Python crescer tomando **o maior bloco livre** da
memória do sistema, e não devolve. Com o firmware da caixa d'água carregado, sobravam ~23 KB
contínuos, e cada conexão HTTPS com o Firebase precisa de ~33 KB: as requisições falhavam
(`MBEDTLS_ERR_*_ALLOC_FAILED`, `X509_ALLOC_FAILED`, `ENOMEM`) e a placa caía da nuvem.

O `caixa-dagua.patch` (sobre o MicroPython v1.29.0) muda duas coisas:

| Mudança | Arquivo | Efeito |
|---|---|---|
| O heap do Python só cresce se deixar 48 KB livres no sistema | `ports/esp32/gccollect.c` | o TLS sempre encontra um bloco grande |
| Buffers do TLS dinâmicos (`CONFIG_MBEDTLS_DYNAMIC_BUFFER`), com o DTLS desligado | `ports/esp32/boards/sdkconfig.base` | o mbedTLS aloca só o tamanho de cada registro |

Medido na placa (28/11): o maior bloco livre passou de **22–23 KB para 48 KB**, sem falhas de
alocação, e a torre atualizou a cada 5,9 s (mediana) com as duas placas ligadas.

Contrapartida: o heap do Python fica perto de 4–5 KB livres com o firmware completo. Se aparecer
`MemoryError`, diminua a reserva (48 → 40 KB) no patch.

Compilar: `firmware/micropython/compilar.sh` (precisa de Docker). Gravar: ver o topo do script.
