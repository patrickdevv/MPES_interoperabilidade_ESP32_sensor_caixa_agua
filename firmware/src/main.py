# A placa sempre executa o main.py como código-fonte. O firmware de verdade está no
# app.py, gravado já compilado (app.mpy) pelo gravar.sh: compilar 30 KB de código na
# própria placa gasta a memória que o TLS do Firebase precisa depois.
import app  # noqa: F401
