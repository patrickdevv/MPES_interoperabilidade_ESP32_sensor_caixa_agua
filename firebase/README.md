# Firebase

O projeto `caixa-dagua-54c28` usa o Realtime Database e o Authentication (e-mail e senha), no plano gratuito Spark. O banco foi criado no modo bloqueado, e só as regras deste repositório liberam o acesso.

| Arquivo | O que é |
|---|---|
| `database.rules.json` | As regras de acesso. Tudo exige login. A administradora lê tudo, cria comandos e muda o limite. Cada placa lê e grava só a própria torre e, nos comandos, só muda o estado de pendente para executado |
| `testar_regras.py` | Entra como a placa da torre A e como a administradora e confere 25 permissões e negações (com o diagnóstico), no emulador local por padrão |
| `emulador.py` | Cria no emulador local as contas de teste e o `/acesso`, para o dashboard local, o simulador e o teste das regras |
| `acesso.example.json` | O formato de `/acesso`, que liga cada conta à torre dela. Só se grava pelo console ou pela CLI, nunca pelo app |

## Publicar as regras

Na raiz do repositório, com a CLI do Firebase:

```
npx firebase-tools login
npx firebase-tools deploy --only database
```

## Testar as regras

No emulador local, que carrega as mesmas regras e não toca no banco real:

```
npx firebase-tools emulators:start --only auth,database     # num terminal, e deixe aberto
python3 firebase/testar_regras.py                             # noutro
```

O teste prepara sozinho as contas do emulador, com o `emulador.py`.

Para conferir as regras já publicadas, o `--producao` roda contra o banco real. As senhas vêm do ambiente e nunca ficam no código, e o `dashboard/config.js` vem do `config.example.js`, preenchido com a configuração do app web do projeto (console, Configurações do projeto, Seus apps).

```
SENHA_PLACA=... EMAIL_ADMIN=... SENHA_ADMIN=... python3 firebase/testar_regras.py --producao
```

Ele grava na torre-a de verdade, deixa o limite dela em 30 e, no fim, mostra como apagar só o ponto de histórico e o comando que criou. Nunca apague `/devices` inteiro, que guarda o histórico real das placas.

## Contas

| Conta | Papel |
|---|---|
| `torre-a@condominio-exemplo.com` | Placa da torre A |
| `torre-b@condominio-exemplo.com` | Placa da torre B |
| As contas da dupla | Administradoras, em `/acesso/admins` |

## A placa

O `firmware/src/firebase.py` é o cliente da placa, em MicroPython, pela API REST. Ele faz o login com a conta da placa e renova o token antes de vencer, e cobre o estado atual, o histórico, os eventos, o limite e os comandos pendentes com confirmação. O topo do arquivo mostra como usar cada chamada.
