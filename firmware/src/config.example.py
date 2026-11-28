# Copie para config.py e preencha. O config.py vai para a placa e NÃO deve ser versionado.
WIFI_SSID = "nome-da-rede"      # ESP32 só conecta em redes 2,4 GHz
WIFI_SENHA = "senha-da-rede"
SERVIDOR_URL = "http://192.168.0.10:8091"   # IP do computador que roda servidor/servidor.py
DISPOSITIVO_ID = "caixa-01"
INVERTER_SLIDER = True           # nesta placa a leitura do slider cresce no sentido contrário

# Firebase: a placa entra com a conta dela, e as regras do banco só deixam
# ela gravar na própria torre (DISPOSITIVO_ID precisa ser a torre dela, ex.: "torre-a").
FIREBASE_API_KEY = "chave-de-api-web-do-projeto"
FIREBASE_DB_URL = "https://seu-projeto-default-rtdb.firebaseio.com"
PLACA_EMAIL = "torre-a@condominio-exemplo.com"
PLACA_SENHA = "senha-da-placa"
