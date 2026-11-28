# APDS-9960 (I2C 0x39): luz ambiente, proximidade e gestos, sem travar o laço principal.
#
# Luz ...... canal "clear" (contagem bruta) e um % relativo em escala logarítmica
#            (próxima da percepção do olho; não é lux calibrado).
# Proximidade 0..255 (maior = mais perto).
# Gestos ... o motor de gestos do chip liga sozinho quando algo chega perto (GPENTH) e
#            enche uma fila (FIFO) com as leituras dos fotodiodos de cima, baixo,
#            esquerda e direita. `gesto()` drena a fila a cada volta do laço e, quando o
#            gesto termina, devolve "cima", "baixo", "esquerda" ou "direita".
#            A direção física depende de como o chip está montado na placa: ajuste
#            ROTACAO se os gestos saírem trocados.
import math

ENDERECO = 0x39

# registradores
ENABLE, ATIME, WTIME, PPULSE, CONTROL, CONFIG2 = 0x80, 0x81, 0x83, 0x8E, 0x8F, 0x90
ID, CDATAL, PDATA, CONFIG3 = 0x92, 0x94, 0x9C, 0x9F
GPENTH, GEXTH, GCONF1, GCONF2, GPULSE, GCONF3, GCONF4 = 0xA0, 0xA1, 0xA2, 0xA3, 0xA6, 0xAA, 0xAB
GFLVL, GSTATUS, GFIFO_U = 0xAE, 0xAF, 0xFC

# ENABLE: PON (liga) | AEN (luz) | PEN (proximidade) | GEN (gestos)
PON, AEN, PEN, GEN = 0x01, 0x02, 0x04, 0x40

LIMIAR_GESTO = 10      # contagem mínima nos 4 fotodiodos para um ponto valer
SENSIBILIDADE = 30     # variação mínima da razão (em %) para reconhecer a direção

# como as direções do chip aparecem para quem olha a placa (ajustado no teste da placa)
ROTACAO = {"cima": "cima", "baixo": "baixo", "esquerda": "esquerda", "direita": "direita"}


class Apds9960:
    def __init__(self, i2c, gestos=True):
        self.i2c = i2c
        self.ok = False
        self.gestos_ok = False
        self._pontos = []
        try:
            if self._ler(ID) not in (0xAB, 0x9C, 0xA8):
                print("APDS-9960: ID inesperado")
            self._escrever(ENABLE, 0x00)
            self._escrever(ATIME, 0xB6)     # luz: 74 ciclos de 2,78 ms (~200 ms)
            self._escrever(WTIME, 0xF6)
            self._escrever(PPULSE, 0x87)    # proximidade: 8 pulsos de 16 us
            self._escrever(CONTROL, 0x09)   # LED 100 mA, ganho de proximidade 4x, de luz 4x
            # reforço de 300% no LED infravermelho (bits LED_BOOST): com 100%, a mão a
            # 5-10 cm não reflete o bastante para o chip entrar no modo de gestos
            self._escrever(CONFIG2, 0x31)
            self._escrever(CONFIG3, 0x00)
            if gestos:
                self._escrever(GPENTH, 40)      # entra no modo gesto com proximidade > 40
                self._escrever(GEXTH, 30)       # sai quando os 4 canais caem abaixo de 30
                self._escrever(GCONF1, 0x40)    # interrupção a cada 4 conjuntos na FIFO
                self._escrever(GCONF2, 0x41)    # ganho 4x, LED 100 mA, espera 2,8 ms
                self._escrever(GPULSE, 0xC9)    # 10 pulsos de 32 us
                self._escrever(GCONF3, 0x00)    # usa os 4 fotodiodos
                self._escrever(GCONF4, 0x00)
            self._escrever(ENABLE, PON | AEN | PEN | (GEN if gestos else 0))
            self.ok = True
            self.gestos_ok = gestos
        except OSError as e:
            print("APDS-9960 indisponivel:", e)

    def _ler(self, reg, n=1):
        d = self.i2c.readfrom_mem(ENDERECO, reg, n)
        return d[0] if n == 1 else d

    def _escrever(self, reg, valor):
        self.i2c.writeto_mem(ENDERECO, reg, bytes([valor]))

    # ------------------------------------------------------------ luz e proximidade
    def luz(self):
        """(bruto, pct) do canal clear, ou (None, None) se o sensor falhar."""
        try:
            b = self._ler(CDATAL, 2)
            bruto = b[0] | (b[1] << 8)
            return bruto, round(math.log10(1 + bruto) / math.log10(65536) * 100)
        except OSError:
            return None, None

    def proximidade(self):
        try:
            return self._ler(PDATA)
        except OSError:
            return None

    # ------------------------------------------------------------ gestos
    def gesto(self):
        """Drena a FIFO de gestos. Devolve a direção quando um gesto termina, senão None."""
        if not self.gestos_ok:
            return None
        try:
            if self._ler(GSTATUS) & 0x01:               # GVALID: há dados na FIFO
                nivel = self._ler(GFLVL)
                if nivel:
                    dados = self._ler(GFIFO_U, nivel * 4)
                    for i in range(0, nivel * 4, 4):
                        u, d, l, r = dados[i], dados[i + 1], dados[i + 2], dados[i + 3]
                        if u > LIMIAR_GESTO and d > LIMIAR_GESTO and l > LIMIAR_GESTO and r > LIMIAR_GESTO:
                            self._pontos.append((u, d, l, r))
                    if len(self._pontos) > 64:
                        self._pontos = self._pontos[-64:]
            if self._pontos and not (self._ler(GCONF4) & 0x01):   # GMODE caiu: gesto acabou
                direcao = self._classificar(self._pontos)
                if direcao is None:
                    print("Gesto nao reconhecido: %d pontos, inicio %s fim %s" % (
                        len(self._pontos), self._pontos[0], self._pontos[-1]))
                self._pontos = []
                return direcao
        except OSError:
            self._pontos = []
        return None

    @staticmethod
    def _razoes(p):
        u, d, l, r = p
        return (u - d) * 100 // (u + d), (l - r) * 100 // (l + r)

    def _classificar(self, pontos):
        if len(pontos) < 4:
            return None
        ud_ini, lr_ini = self._razoes(pontos[0])
        ud_fim, lr_fim = self._razoes(pontos[-1])
        dud, dlr = ud_fim - ud_ini, lr_fim - lr_ini
        if abs(dud) < SENSIBILIDADE and abs(dlr) < SENSIBILIDADE:
            return None
        if abs(dud) >= abs(dlr):
            direcao = "cima" if dud < 0 else "baixo"
        else:
            direcao = "direita" if dlr > 0 else "esquerda"
        return ROTACAO.get(direcao, direcao)
