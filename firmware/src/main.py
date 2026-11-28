# A placa sempre executa o main.py como código-fonte. O firmware de verdade está no
# app.py, gravado já compilado (app.mpy) pelo gravar.sh: compilar 30 KB de código na
# própria placa gasta a memória que o TLS do Firebase precisa depois.
#
# Se o app nem chegar a rodar (um erro ao importar, um sensor que não responde no I2C),
# a placa ficaria parada no REPL, offline para sempre: o erro vai para o erro.log (que o
# diagnóstico sobe ao Firebase no próximo boot) e ela reinicia em 10 s. Ctrl-C nesses
# 10 s deixa no REPL, para gravar de novo.
try:
    import app  # noqa: F401
except Exception as e:
    import sys
    import time
    import machine
    sys.print_exception(e)
    try:
        with open("erro.log", "a") as f:
            f.write("--- erro ao iniciar o app\n")
            sys.print_exception(e, f)
        machine.RTC().memory(b'{"mot": "erro ao iniciar o app (erro.log)"}')
    except Exception:
        pass
    print("Reiniciando em 10 s (Ctrl-C para ficar no REPL)")
    time.sleep(10)
    machine.reset()
