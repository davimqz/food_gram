# 07 — Recommendation Engine v1

## Objetivo

Etapa 7 do `ROADMAP.md`: produzir recomendações determinísticas e explicáveis em um
worker separado, acionado com segurança após cada nova avaliação.

## Prompt

Executar o plano das etapas 5–9 com boas práticas, verificações funcionais, concorrência,
segurança e registro no AI-log depois de cada etapa.

## Resposta / decisões

- **Outbox transacional**: review, média atômica e `review.created` são confirmados no
  mesmo commit PostgreSQL; indisponibilidade do Redis não perde o evento.
- **Redis Stream/consumer group**: entrega é pelo menos uma vez, com recuperação por
  `XAUTOCLAIM`, ACK somente depois do commit, cinco tentativas e dead-letter stream.
- **Idempotência persistente**: `processed_jobs.job_id` usa chave primária e
  `ON CONFLICT DO NOTHING`; duplicatas continuam seguras após restart.
- **Ranking auditável**: seis fatores 0–1, pesos explícitos, fallback neutro 0,5,
  contribuições e explicação são armazenados junto do score.
- **Execução vazia explícita**: `recommendation_runs` diferencia “pronto sem candidatos”
  de “pendente”.
- **Concorrência controlada**: quatro mensagens podem estar em voo; a substituição
  global do ranking usa advisory lock transacional para impedir recomputações sobrepostas.

## Alterações

- Adicionados bairro opcional em usuário/restaurante e migration para recomendações,
  execuções, outbox e jobs processados.
- Implementados engine determinístico, relay, consumidor, retries/dead letter e rota
  `GET /recommendations`.
- Criada tela Next.js de recomendações e bairro opcional no cadastro.
- Adicionado serviço `worker` ao Compose e execução do worker no E2E do CI.
- Criados testes de fatores, cold start, dados esparsos, ausência de localização,
  ordenação, exclusão, outbox, persistência, duplicata, retry e dead letter.

## Justificativa

Publicar diretamente no Redis depois do commit abriria uma janela em que a review existe
mas o evento se perde. Publicar antes do commit criaria o inverso. A outbox resolve essa
fronteira. Como o relay pode repetir `XADD`, idempotência precisa estar no PostgreSQL. O
score permanece código determinístico; nenhuma LLM participa do ranking.

## Teste

Verificações observadas durante a implementação:

```text
pytest: 48 testes passaram
Ruff: passou
mypy: 21 arquivos sem erros
Alembic upgrade + check: passou, sem drift
build backend: passou
build frontend: passou, 8 rotas
Redis/PostgreSQL real: status ready, candidate_present=true
XPENDING após processamento: 0
dead-letter após fluxo saudável: 0
outbox sem publicação após fluxo: 0
Playwright review -> worker -> recomendação: 1 teste passou
```

O primeiro build frontend falhou porque a fixture `Restaurant` não continha o novo
campo `neighborhood`; a fixture foi corrigida. O primeiro E2E ampliado interrompia uma
navegação durante `page.reload()`: logs mostraram jobs processados e apenas uma consulta
à rota. O teste passou a aguardar a URL, verificar consistência eventual pela API e só
então recarregar a UI; a repetição passou.

## Resultado

Uma review confirmada gera trabalho recuperável, o worker persiste um ranking explicável
e a interface exibe eventualidade e estado vazio corretamente. Duplicatas e falhas
possuem caminhos testados, sem transformar o Redis na fonte de verdade.

## Aprendizado

Estado “vazio” também precisa de materialização própria: sem `recommendation_runs`, uma
execução válida sem candidatos seria indistinguível de atraso do worker. A falha E2E
também reforçou que polling deve observar a condição de negócio, não interromper
navegações repetidamente.
