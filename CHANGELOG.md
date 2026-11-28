# Changelog

O formato segue o [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/), e as versões seguem o [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.1.0] - 2026-11-28

Sprint 0, concepção.

### Adicionado
- Especificação com a ideação, o escopo, as funcionalidades com critério de aceite, as interfaces, a arquitetura, o modelo de dados no Firebase, as regras de acesso, os riscos e o plano de versões (`docs/especificacao.md`).
- Protótipo anterior à especificação: firmware em MicroPython com o slider como nível, bar graph, LED RGB, buzzer, display, temperatura do HTU21D e luz do APDS-9960, servidor local com SQLite e SSE e dashboard com várias caixas.

### Limitações conhecidas
- O protótipo ainda manda os dados para o servidor local, e não para o Firebase.
- Proximidade, gestos, acelerômetro e som ainda não são lidos, e o slider ainda é o nível, e não o limite.
