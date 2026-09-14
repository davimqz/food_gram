# 08 — Demonstração de concorrência de likes

## Objetivo

Etapa 8 do `ROADMAP.md`: demonstrar de forma reproduzível a perda de atualização no
read-modify-write e provar as invariantes da rota de produção.

## Prompt

Executar o plano das etapas 5–9 com verificações de segurança, funcionamento e
concorrência, registrando decisões e resultados reais no AI-log.

## Resposta / decisões

- **Serviço inseguro isolado**: `backend/unsafe_demo` não é importado por
  `app.main`, só é iniciado pelo perfil Compose `unsafe-demo` e porta
  `127.0.0.1:8001`.
- **Corrida reproduzível**: a versão insegura lê o contador, entra numa barreira
  configurável e só então escreve o valor lido + 1; assim requisições distintas fazem
  overwrite do mesmo valor.
- **Locust com usuários distintos**: cada usuário dispara um único like. A UNIQUE
  constraint mantém as linhas corretas e isola a demonstração no contador.
- **Verificação independente**: após o Locust, o executor consulta Postgres para contar
  `likes` e `restaurants.like_count`, não confia somente na resposta HTTP.

## Alterações

- Criados perfil e serviço `unsafe-demo`, healthcheck e endpoint de reset somente para
  o restaurante temporário selecionado.
- Adicionados locustfile, executor, targets Make, dependência Locust e documentação de
  uso.
- Incluído smoke Locust seguro/inseguro de cinco usuários no CI e ampliadas verificações
  de Ruff, Bandit e auditoria de dependências para o código novo.
- Atualizado `docs/concurrency.md` com as medições reais abaixo.

## Justificativa

Separar código didático inseguro evita que ele seja registrado acidentalmente no backend
produtivo. A rota insegura ainda mantém a UNIQUE para evidenciar que integridade de linhas
não basta para corrigir uma atualização derivada: somente o `UPDATE count = count + 1`
atômico preserva o contador.

## Teste

Medição local em 03/09/2026, 20 usuários distintos e uma requisição por usuário:

```text
unsafe: esperado 20, contador 1, linhas únicas 20, falhas 0,
        28,59 req/s, p50 680 ms, p95 690 ms, p99 690 ms
safe:   esperado 20, contador 20, linhas únicas 20, falhas 0,
        40,95 req/s, p50 470 ms, p95 480 ms, p99 480 ms
```

O primeiro executor tentou criar usernames longos demais e recebeu HTTP 422. O gerador foi
corrigido para respeitar o limite da API; também passou a limpar restaurante e usuários se
o preparo falhar. A primeira versão usava `@test.invalid`, que o validador de e-mail
recusou; foi substituído por `@test.com`. As duas tentativas interrompidas tiveram os
restaurantes temporários removidos antes da medição final.

## Resultado

A perda de atualização foi observada de maneira determinística sem contaminar a rota de
produção. A implementação segura manteve simultaneamente `N` linhas únicas e
`like_count == N`.

## Aprendizado

Uma constraint UNIQUE resolve duplicação, não uma atualização read-modify-write. A
demonstração também mostrou que geradores de carga são clientes reais da API: seus dados de
semente precisam obedecer às mesmas validações de username e e-mail do produto.
