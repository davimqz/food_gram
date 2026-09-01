# food_gram

## Sobre o projeto

Rede social de restaurantes (linha Letterboxd/Beli): avaliação de restaurantes, diário
de visitas, listas, seguir pessoas, curtir/comentar e recomendação personalizada baseada
no comportamento de cada usuário (Taste Profile). Projeto acadêmico com foco extra em
concorrência (likes/reviews/feed/ranking simultâneos) e recomendação explicável — não é
só "restaurante mais bem avaliado", é "restaurante que você provavelmente vai gostar".

Ideação completa e critérios de avaliação em `ai-log/01-ideacao.md`. Roadmap por etapas
em `ROADMAP.md`.

## Stack

- **Frontend**: Next.js / React
- **Backend**: FastAPI (Python)
- **Banco**: PostgreSQL
- **Fila/cache**: Redis
- **Processamento assíncrono**: workers Python (feed, ranking, recomendação)
- **Infra local**: Docker Compose (tudo roda em uma máquina)
- **Testes**: pytest (unitário/integração), Locust (carga)

## Como rodar localmente

Projeto ainda no início — comandos de setup entram aqui conforme cada etapa do
`ROADMAP.md` for implementada. Por enquanto: `docker compose up` sobe Postgres e Redis
(ver `infra/docker-compose.yml`).

## Convenções

- Código sem comentários explicando o óbvio — só quando uma decisão não é óbvia pelo
  nome das coisas.
- Cada etapa do `ROADMAP.md` fecha com um commit próprio, não um commit gigante no final.
- Uso de IA no desenvolvimento vai registrado em `ai-log/`, um arquivo por etapa
  (prompt, o que foi sugerido, o que foi alterado e por quê, como foi testado).
