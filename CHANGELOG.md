# Changelog

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e as versões seguem o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.3.0] - 2026-11-28

Sprint 2, conectividade e dados. A placa deixa de mandar para o servidor local e grava direto no Firebase, com a conta dela.

### Adicionado
- Regras de acesso do Realtime Database (`firebase/database.rules.json`), já publicadas no projeto: cada placa lê e grava só a própria torre, e a administradora lê tudo e grava só comandos e limite (RNF03). O `firebase/testar_regras.py` confere 21 permissões e negações. (#2)
- Cliente do Firebase para a placa em MicroPython (`firmware/src/firebase.py`): login com e-mail e senha da placa, renovação do token antes de vencer, estado, histórico, eventos, limite e comandos sem repetição. (#2)
- `firebase.json` e `.firebaserc` do projeto `caixa-dagua-54c28`, e os modelos `dashboard/config.example.js` e `firebase/acesso.example.json`. (#2)
- A placa grava em `devices/{torre}/`: `latest` e `status` a cada 5 s e na hora em que o estado muda (F11), `history` a cada 30 s com nível, temperatura, umidade e luz (F12) e `events` ao entrar em alerta (`nivel_alerta`), no crítico (`nivel_critico`) ou ao voltar ao normal (`normalizado`). (#4)
- Umidade do HTU21D, exigida pelo histórico. (#4)
- Status da nuvem no rodapé do display (`nuvem ok`, `sem nuvem`, `sem wi-fi`). (#4)

### Alterado
- A rede roda numa thread separada (`_thread`): o laço do LED, dos bipes, do bar graph e do display nunca espera a internet, e sem rede tudo o que é local continua funcionando, com o Wi-Fi reconectando sozinho a cada 15 s (RNF01, RNF02, F13). (#4)
- Temperatura e umidade são lidas em etapas, sem a pausa de 55 ms que havia no laço principal (RNF02). (#4)
- As requisições do `firebase.py` ganharam tempo limite de 8 s, para uma conexão travada não parar a placa. (#4)
- `config.example.py`: sai a URL do servidor local, e o `DISPOSITIVO_ID` passa a ser a torre da conta da placa (`torre-a` ou `torre-b`). (#4)

### Decisões
- O slider continua sendo o nível da água (decisão da dupla em 28/11). A especificação, que prevê o nível pela proximidade e o slider como ajuste do limite (F01 e F03), precisa ser atualizada e validada com o professor.

### Limitações conhecidas
- O limite mínimo está fixo em 25% na placa: `config/limite` e os comandos do dashboard ainda não são lidos (v1.0.0).
- O dashboard lendo do Firebase está em revisão (#3, v0.4.0). Até lá, o servidor local e o dashboard antigo continuam no repositório, mas nenhuma placa envia mais para eles.
- Proximidade, gestos, acelerômetro, som, as telas e a navegação pelo botão (v0.2.0) ainda não foram feitos.
- Depois de reiniciar, a placa leva cerca de 30 s (Wi-Fi e login) até voltar a enviar, e o dashboard a mostra como offline nesse intervalo.

## [0.1.0] - 2026-11-28

Sprint 0, concepção.

### Adicionado
- Especificação com a ideação, o escopo, as funcionalidades com critério de aceite, as interfaces, a arquitetura, o modelo de dados no Firebase, as regras de acesso, os riscos e o plano de versões (`docs/especificacao.md`).
- Protótipo anterior à especificação: firmware em MicroPython com o slider como nível, bar graph, LED RGB, buzzer, display, temperatura do HTU21D e luz do APDS-9960, servidor local com SQLite e SSE e dashboard com várias caixas.

### Limitações conhecidas
- O protótipo ainda manda os dados para o servidor local, e não para o Firebase.
- Proximidade, gestos, acelerômetro e som ainda não são lidos, e o slider ainda é o nível, e não o limite.
