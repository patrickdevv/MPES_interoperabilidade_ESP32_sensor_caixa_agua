# Acelerômetro MMA8452Q (I2C 0x1D) e sensor de som (A36), lidos a cada volta do laço,
# sem esperas. Os dois dão um nível RELATIVO de 0 a 100 (o som não é dB: não há calibração).
#
# Vibração: desvio do módulo da aceleração em relação à média recente (tira a gravidade
#           e a inclinação da placa), em mg, convertido para 0..100.
# Som:      amplitude pico a pico de uma rajada curta de leituras do ADC, convertida para
#           0..100 e suavizada.
import machine

MMA = 0x1D
MG_POR_PONTO = 4        # vibração: 4 mg de desvio = 1 ponto (400 mg ou mais = 100)
AMOSTRAS_SOM = 64       # leituras do ADC por volta (~0,6 ms)


class Vibracao:
    def __init__(self, i2c):
        self.i2c = i2c
        self.ok = False
        self.media = None
        self.nivel = 0
        self.aquecendo = 20       # descarta as primeiras leituras depois de ligar
        try:
            if i2c.readfrom_mem(MMA, 0x0D, 1)[0] != 0x2A:
                print("MMA8452Q: ID inesperado")
            i2c.writeto_mem(MMA, 0x2A, b"\x00")   # standby para configurar
            i2c.writeto_mem(MMA, 0x0E, b"\x00")   # escala de 2 g (1024 pontos = 1 g)
            i2c.writeto_mem(MMA, 0x2A, b"\x19")   # 100 Hz, ativo
            self.ok = True
        except OSError as e:
            print("MMA8452Q indisponivel:", e)

    def atualizar(self):
        if not self.ok:
            return None
        try:
            d = self.i2c.readfrom_mem(MMA, 0x01, 6)
        except OSError:
            return None
        soma = 0
        for i in (0, 2, 4):
            v = (d[i] << 8 | d[i + 1]) >> 4
            if v > 2047:
                v -= 4096
            soma += v * v
        modulo = soma ** 0.5                     # em 1/1024 g
        if self.aquecendo:
            self.aquecendo -= 1
            self.media = modulo
            return 0
        if self.media is None:
            self.media = modulo
        self.media += (modulo - self.media) * 0.05
        desvio_mg = abs(modulo - self.media) * 1000 / 1024
        instantaneo = min(100, int(desvio_mg / MG_POR_PONTO))
        # sobe na hora, desce devagar: um pico fica visível por um instante
        self.nivel = instantaneo if instantaneo > self.nivel else int(self.nivel * 0.9)
        return self.nivel


class Som:
    def __init__(self, pino=36):
        self.adc = machine.ADC(machine.Pin(pino))
        self.adc.atten(machine.ADC.ATTN_11DB)
        self.nivel = 0
        self.base = None    # chiado de fundo (pico a pico típico em silêncio), em média móvel
        self.amostras = [0] * AMOSTRAS_SOM   # reaproveitada: o laço não cria lista nova
        self.ult = [0, 0]                    # as 2 medições anteriores (para a mediana de 3)

    def atualizar(self):
        ler = self.adc.read
        amostras = self.amostras
        for i in range(AMOSTRAS_SOM):
            amostras[i] = ler()
        amostras.sort()
        # faixa entre a 4ª menor e a 4ª maior leitura: descarta picos isolados de
        # interferência (o rádio do Wi-Fi gera alguns no ADC) sem perder o som real
        pp = amostras[-4] - amostras[3]
        if self.base is None:
            self.base = pp
        elif pp < self.base * 2:
            # só aprende com o ambiente silencioso (som alto não vira "fundo")
            self.base += (pp - self.base) * 0.02
        # em repouso o chiado vai até ~2x a média; 100 = ~2500 pontos acima dela (palma forte)
        medida = min(100, max(0, int((pp - self.base * 1.5) * 100 / 2500)))
        # mediana das 3 últimas medições: um pico só conta se aparecer em 2 seguidas.
        # A interferência do rádio Wi-Fi no ADC dura uma medição; som de verdade, várias.
        a, b = self.ult
        instantaneo = max(min(a, b), min(max(a, b), medida))
        self.ult[0], self.ult[1] = b, medida
        self.nivel = instantaneo if instantaneo > self.nivel else int(self.nivel * 0.9)
        return self.nivel
