# 05 — Social: follow, like e feed

## Objetivo

Etapa 5 do `ROADMAP.md`: implementar follow idempotente, like de restaurante com
contador atômico e feed com avaliações do próprio usuário e de quem ele segue. O caso de
like concorrente precisava preservar tanto a unicidade da linha quanto o contador.

## Prompt

O pedido foi executar o plano das etapas 5–9 seguindo boas práticas e fechar cada etapa
somente depois de testes funcionais, concorrentes, estáticos e de segurança.

## Resposta / decisões

- **Like pertence a restaurante**: o schema e o roadmap foram tratados como fontes de
  verdade. As referências a like de review em `docs/concurrency.md` foram corrigidas.
- **Operações idempotentes**: `POST /follow` e `POST /restaurants/{id}/like` retornam
  sucesso sem duplicar dados quando repetidos. O primeiro insert retorna 201 e a
  repetição retorna 200 com `created=false`.
- **Postgres arbitra a concorrência**: os inserts usam `ON CONFLICT DO NOTHING` sobre as
  constraints UNIQUE existentes. O contador só é incrementado quando o insert retorna
  uma nova linha, por `like_count = like_count + 1` na mesma transação.
- **Feed query-on-read**: nesta etapa o feed é uma consulta única com joins, paginação e
  ordem determinística (`created_at DESC, id DESC`). Materialização via worker continua
  fora do escopo atual.
- **Identidade de demonstração**: foi adicionado lookup case-insensitive por username
  para a interface da Etapa 6, sem apresentar isso como autenticação real.
- **Gate repetível**: dependências de desenvolvimento foram separadas e um Makefile e
  workflow de CI passaram a executar lint, tipos, migrações, testes e segurança.

## Alterações

- Adicionados schemas e router social, `Restaurant.like_count`, migration Alembic,
  lookup por username e respostas aninhadas do feed.
- Adicionados testes HTTP e dois testes com conexões reais: vinte usuários curtindo o
  mesmo restaurante e vinte requisições simultâneas do mesmo usuário.
- Portas locais foram limitadas a `127.0.0.1` no Compose e os serviços ganharam
  healthchecks.
- README e documentos de concorrência/comunicação foram alinhados ao código atual.

## Justificativa

Checar duplicação com um SELECT antes do INSERT reabriria uma janela de corrida. A
constraint UNIQUE, combinada com `ON CONFLICT`, garante o resultado mesmo quando as
requisições chegam juntas. Da mesma forma, calcular o contador em Python produziria lost
update; a expressão no próprio UPDATE deixa o Postgres serializar a alteração da linha.

O feed inclui o usuário atual porque foi a decisão de produto registrada no plano e
porque isso também transforma o feed em histórico útil antes que alguém seja seguido.

## Teste

Gate executado da raiz com `make verify-backend`:

```text
ruff check/format: passou
mypy app: passou, 15 arquivos verificados
alembic upgrade head + alembic check: passou, sem drift
pytest -q: 40 passed in 2.37s
bandit -ll: nenhum achado médio/alto
pip-audit: nenhuma vulnerabilidade conhecida
```

Também foram executados:

```text
docker-compose config --quiet: passou
build da imagem backend: passou (contexto reduzido por .dockerignore)
GET /health em container: {"status":"ok"}
OpenAPI smoke: rotas social/follow/feed presentes
git diff --check: passou
```

O Docker Compose v1.29 instalado localmente falhou ao recriar containers com Docker 29
por um erro interno `ContainerConfig`. Os containers de Postgres e Redis foram
restaurados sem remover o volume. A imagem foi validada diretamente na mesma rede Docker;
o workflow usa Compose v2.

## Resultado

Follow, like e feed funcionam fim a fim. Vinte likes concorrentes de usuários distintos
terminam com contador 20; vinte likes concorrentes do mesmo usuário terminam com uma
linha e contador 1. Duplicações não viram erro para o cliente e não alteram o contador.

## Aprendizado

Idempotência e update atômico resolvem problemas diferentes e precisam trabalhar
juntos: a UNIQUE impede duas linhas para a mesma intenção, enquanto o UPDATE atômico
impede que intenções diferentes percam incrementos. O teste concorrente cobre ambos os
casos separadamente e evita uma falsa sensação de segurança baseada apenas em testes
sequenciais.
