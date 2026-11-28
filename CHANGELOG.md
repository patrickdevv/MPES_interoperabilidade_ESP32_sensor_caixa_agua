# Changelog

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e as versões seguem o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

### Adicionado
- Na capa, a seção "Veja funcionando", com o vídeo de apresentação de 59 s (`dashboard/docs/nivel-comercial.mp4`), narrado e com legendas em português (`nivel-comercial.vtt`). O vídeo mostra o sistema real com os dados de um condomínio fictício, gerados só no emulador local. Ele só carrega quando a pessoa aperta o play, e o service worker não guarda nada de `docs/`.

## [1.0.0] - 2026-11-28

Sprint 4, comandos, alarmes e fechamento.

### Adicionado
- A placa executa os comandos do dashboard e confirma cada um (RF08, RF09): busca os pendentes a cada 5 s, executa e marca como `executado` com o horário do servidor; um pendente há mais de 10 min vira `vencido` sem executar, então nada se repete depois de reiniciar. Comandos: `limite` (aplica e grava `config/limite`), `mensagem` (OLED por 10 s), `reconhecer` (alarmes ativos) e `bomba` (relé D33, estado real em `latest.bombaLigada`).
- No boot, a placa volta com o último limite de `config/limite`.
- Seletor de rede na tela Conexão: AUTO, só o Wi-Fi do local ou só o hotspot, gravado na placa.
- Recuperação automática da conexão: reconexão do Wi-Fi após 60 s sem envio, watchdog de hardware de 60 s e reinício após 2,5 min sem envio.
- Tabela de testes (`docs/testes.md`) e README com instalação, configuração, uso e limitações.
- App instalável (PWA): `dashboard/manifest.webmanifest`, ícones da gota em `dashboard/icones/` (192, 512, maskable e o do iPhone) e o `dashboard/sw.js`, que guarda só a casca do sistema (HTML, CSS, JS, ícones e fontes) e nunca as chamadas do Firebase. A página abre mesmo sem rede, e os dados continuam vindo só do banco. Na capa, o botão "Instalar app" aparece quando o navegador oferece a instalação, e no iPhone mostra como adicionar à Tela de Início.
- Testes das regras do firmware (`testes/test_firmware.py`, com `python3 -m unittest discover testes`): o estado com a histerese, o bar graph e os alarmes, lidos do próprio `app.py`, sem a placa. O teste das regras de acesso do banco (`firebase/testar_regras.py`) passa a rodar no emulador local, e o banco real só com `--producao`.
- Na capa, o bloco "Especificação do protótipo", com o PDF para baixar (`dashboard/docs/nivel-especificacao-v1.4.pdf`), e o link "Especificação" no menu.

### Alterado
- Uma requisição a cada 5 s com o último valor lido e, no mesmo pacote, os eventos, o histórico, o limite e os reconhecimentos (menos conexões TLS). Picos de vibração não viram mais evento (a vibração continua lida e mostrada).
- O envio do estado tem prioridade sobre a busca de comandos; o envio imediato ao mudar de estado fica limitado a 1 a cada 3 s; histerese de 4 pontos.
- Potência do Wi-Fi em 13 dBm, DNS guardado por 10 min e coleta de lixo antes de cada rodada de rede.
- `firmware/gravar.sh` exige a porta da placa.
- Celular: o topo do sistema vira uma barra só de 56 px (gota, online, tema, som, conta e sair), e Painel e Dados vão para uma barra de navegação embaixo, como num app. Os títulos, os indicadores, os filtros (as torres rolam de lado), o gráfico e a tabela foram ajustados para 360 a 390 px, sem rolagem lateral. No computador, nada muda.
- Celular: na capa, o menu fica só com o tema, o instalar e o Entrar, e o herói, as seções e o rodapé ganham tamanhos e espaços de celular. No login, a vitrine das caixas sai, e o formulário vem logo.
- `firebase.json`: `sw.js` e o manifest com `Cache-Control: no-cache`, para uma versão nova chegar logo.
- `dashboard/sw.js`: os arquivos do próprio site vêm sempre da rede primeiro, e o cache só serve para abrir sem internet. Um deploy novo chega inteiro, sem trocar o nome do cache à mão. As fontes e o SDK do Firebase, que têm a versão no endereço, seguem vindo do cache.
- A especificação passa a descrever o slider como o nível (F01), o limite na tela Limite com gestos e botão (F03), as seis telas e a proximidade acendendo o display, como decidido em 28/11. Falta validar com o professor.
- O README descreve o sistema de hoje: o que a placa grava, torres novas pelo `/acesso`, a gravação com o `gravar.sh`, todo o hardware usado e os testes.
- O `dashboard/estilo.css`, que tinha passado de 500 linhas, vira três: `base.css` (cores, temas, animações e peças comuns), `capa.css` (capa e login) e `sistema.css` (Painel e Dados). Nenhuma regra mudou.
- A regra do estado (crítico até o limite, atenção até 25 pontos acima) fica num lugar só no sistema web, `dashboard/regras.js`, com teste em `testes/dashboard.test.mjs` (`node --test`).

### Corrigido
- A placa caía do Firebase por falta de memória para o TLS (o heap do Python tomava o maior bloco livre do sistema). MicroPython v1.29.0 recompilado (`firmware/micropython/`): o heap só cresce se deixar 48 KB livres, e os buffers do TLS são dinâmicos. O maior bloco livre passou de 22–23 KB para 48 KB; com as duas placas ligadas, a torre-a atualizou a cada 5,9 s (mediana), sem pausas acima de 15 s.
- Confirmação de comando recusada (a resposta da primeira tentativa se perdia e a regra recusava a segunda) virava um ciclo de falhas até a placa reiniciar: agora é descartada como já confirmada.
- Um 401 de regra recusada apagava o token e forçava um login novo a cada rodada: só o token vencido refaz o login.
- O vigia da nuvem contava falha mesmo quando o estado tinha subido.
- Painel: a tampa aparecia "Aberta" com a luz a partir de 50%, numa sala clara, enquanto a placa só abre o alarme com a luz acima de 90% por 3 s. Agora o painel segue a lista de alarmes que a placa manda.
- Dados: o esqueleto da tabela, enquanto carrega, tem 6 linhas de 6 colunas, como a tabela.

### Removido
- O servidor local da v0.1.0 (`servidor/`) e o contrato da API dele (`contrato/openapi.yaml`). O firmware grava direto no Firebase desde a v0.3.0, e nada mais chamava os dois.
- No sistema web, os nomes de evento e de estado do protocolo antigo, que nenhuma versão da placa ou do simulador manda, e o palpite da bomba pela vibração, já que a placa sempre manda `bombaLigada`.

### Limitações conhecidas
- A conexão TLS por requisição deixa a placa perto do limite de memória: às vezes uma requisição falha ou trava, e a torre fica offline até a recuperação automática (até ~2,5 min).
- O intervalo real entre atualizações fica entre 5 e 10 s.
- Os comandos ainda precisam ser confirmados com as placas na demonstração (ver `docs/testes.md`).
- A direção dos gestos e os limiares de vibração, ruído e proximidade foram calibrados só por observação.
- Firmware em MicroPython, e não em PlatformIO.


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

## [0.2.0] - 2026-11-28

Sprint 1, dispositivo e interface local. Fechada depois da 0.3.0 e da 0.4.0: a conectividade e o dashboard ficaram prontos antes, e a interface local entrou por cima deles, sem mudar o que já estava publicado. O slider continua sendo o nível da água (decisão da dupla), e o parâmetro ajustável na placa (RF03) é o limite mínimo.

### Adicionado
- Todos os sensores obrigatórios lidos (RF01): proximidade, gestos e luz do APDS-9960, vibração do MMA8452Q e ruído relativo do microfone, além de temperatura e umidade. Drivers em `firmware/src/apds9960.py` e `firmware/src/vibracao_som.py`.
- Seis telas no OLED: Nível, Ambiente, Bomba, Limite, Conexão (torre, rede, sinal, nuvem e último envio) e Alarmes (RF02).
- Botão: clique troca de tela e segurar 1 s reconhece o alarme. Gestos: direita e esquerda navegam, cima reconhece. Na tela Limite, cima e baixo (ou segurar o botão) mudam o limite de 5 em 5, de 10 a 60% (RF03), gravado em `config/limite` com origem `placa`.
- O estado segue o limite: crítico no limite ou abaixo, atenção até limite + 25.
- Alarmes de nível, tampa aberta (luz acima de 90% por 3 s) e possível vazamento (umidade acima de 85%), sinalizados no LED e no display e registrados como eventos, com o reconhecimento feito na placa gravado no evento (RF10). LED vermelho piscando até reconhecer e fixo depois.
- Picos de vibração e de ruído como eventos, e "bomba ligada" quando os dois passam do limiar por 2 s.
- Proximidade acende o display, que apaga após 60 s sem ninguém e sem alarme pendente.
- Wi-Fi com contingência (`WIFI_REDES` e `HOTSPOT_SSID`/`HOTSPOT_SENHA` no `config.py`): a placa tenta as redes em ordem e troca se uma não conectar em 15 s ou ficar 45 s sem conseguir enviar ao Firebase.
- `firmware/gravar.sh`: compila os módulos com `mpy-cross` e grava a placa.

### Alterado
- `latest` e `status` vão numa requisição só (atualização de vários caminhos, com as regras valendo para cada um), metade do tempo numa rede lenta.
- O `main.py` só importa o `app`, que vai compilado (`.mpy`): compilar o firmware na placa gastava a memória que o TLS precisa.

### Corrigido
- A nuvem caía depois de alguns minutos (`ENOMEM`/`ETIMEDOUT`) por falta de memória para o TLS: pilha da thread de rede em 12 KB, menos lixo no laço e coleta periódica.
- Ruído falso pela interferência do rádio Wi-Fi no microfone: faixa aparada, mediana de 3 medições, limiar 85 e no máximo 1 evento por minuto; nenhum evento de pico nos 15 s depois de ligar.

### Limitações conhecidas
- A direção dos gestos e os limiares de vibração, ruído e proximidade ainda precisam ser validados com as placas (os gestos já são detectados).
- O dashboard mostra a tampa aberta com luz acima de 50%, e a placa só acima de 90%: numa sala iluminada (~80%) os dois discordam.
- A placa ainda não executa os comandos do dashboard (v1.0.0).

## [0.1.0] - 2026-11-28

Sprint 0, concepção.

### Adicionado
- Especificação com a ideação, o escopo, as funcionalidades com critério de aceite, as interfaces, a arquitetura, o modelo de dados no Firebase, as regras de acesso, os riscos e o plano de versões (`docs/especificacao.md`).
- Protótipo anterior à especificação: firmware em MicroPython com o slider como nível, bar graph, LED RGB, buzzer, display, temperatura do HTU21D e luz do APDS-9960, servidor local com SQLite e SSE e dashboard com várias caixas.

### Limitações conhecidas
- O protótipo ainda manda os dados para o servidor local, e não para o Firebase.
- Proximidade, gestos, acelerômetro e som ainda não são lidos, e o slider ainda é o nível, e não o limite.
