# Changelog

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e as versões seguem o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.4.0] - 2026-11-28

Sprint 3, dashboard de monitoramento. O dashboard passa a ler o Firebase e vira o sistema web da Nível, publicado em https://caixa-dagua-54c28.web.app.

### Adicionado
- Sistema web da Nível (`dashboard/`): capa pública com a história da empresa, login da administradora e as abas Painel e Dados. Sem login, o Painel e os Dados não abrem, e o banco recusa a leitura (F14, RNF03). (#3, #6)
- Painel em tempo real, sem recarregar a página: cada torre desenhada como uma caixa d'água em corte, com a água na cor do estado (normal, atenção, crítico, sem sinal), a linha do limite e o online ou offline pelo horário do servidor, com 15 s sem envio (F15, RF06). Frase de resumo, indicadores e o alerta ativo com "Reconhecer alarme". (#6)
- Dados: gráfico de nível, temperatura ou umidade com filtro por torre e por período (15 min, 1 h, 24 h), em que só o período pedido desce do banco (F16, RF07), resumo do período, tabela das leituras, eventos e CSV do que está filtrado (F20). (#3, #6)
- Comandos de limite, mensagem para o zelador, reconhecer alarme e bomba, cada um com o estado de pendente até a placa confirmar como executado (F17, F18, RF08, RF09). (#3, #6)
- Simulador de torre (`firebase/simular_torre.py`) e emulador local do Firebase (`firebase/emulador.py`): os testes com dados simulados rodam só no computador, e o sistema aberto em `localhost` usa só o emulador. O banco real fica só com os dados das placas. (#3)

### Corrigido
- Revisão do #3: o botão da bomba segue o estado real da torre escolhida, sair limpa a tela, o histórico é reassinado a cada 5 min, um dado antigo não faz bipar ao abrir, o CSV baixa no Firefox e no Safari, o login diferencia sem internet de senha errada, e o simulador não para em erro de rede e aceita o `config.js` copiado do console. (#3)

### Limitações conhecidas
- A placa ainda não executa os comandos do dashboard: eles ficam pendentes até a v1.0.0. Hoje só o simulador os confirma.
- A tampa aparece como aberta sempre que a luz passa de 50%, então uma placa fora da caixa, numa sala iluminada, mostra a tampa aberta.
- A v0.2.0 (dispositivo e interface local: proximidade, gestos, acelerômetro, som, telas e navegação) segue em aberto.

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
