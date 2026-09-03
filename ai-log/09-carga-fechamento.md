# 09 — Carga e fechamento da Entrega 1

## Objetivo

Etapa 9 do `ROADMAP.md`: testar os fluxos da Entrega 1 sob carga, verificar invariantes
de banco/worker, documentar resultados medidos e revisar a documentação final.

## Prompt

Executar o plano das etapas 5–9 com boas práticas, verificações funcionais, segurança e
registro no AI-log após cada etapa.

## Resposta / decisões

- **Perfis reproduzíveis**: Locust executa 10 usuários por 30 s, 50 por 3 min e 100 por
  5 min; o CI mantém somente smoke de 5 usuários por 10 s.
- **Fluxo completo**: o locustfile combina criar/identificar usuário, review, follow,
  like, feed e leitura de recomendações, em vez de medir uma rota isolada.
- **Verificação independente**: o executor inspeciona PostgreSQL e Redis após a carga:
  contador de likes, agregados de rating, UNIQUE, deadlocks, outbox, mensagens pendentes
  e dead-letter.
- **Dados efêmeros**: restaurantes, usuários, eventos da outbox e jobs processados do
  prefixo de carga são removidos; a limpeza foi confirmada com zero usuários/restaurantes
  temporários e zero outbox pendente.

## Alterações

- Criados `loadtest/locustfile_mvp.py` e `loadtest/run_mvp_load.py`.
- Adicionados targets Make para smoke, 10, 50 e 100 usuários; o CI ganhou o smoke do
  fluxo completo depois de backend, worker e demonstração de concorrência.
- Atualizados `ROADMAP.md`, README, diagrama de arquitetura, documentação de carga e
  instruções do diretório `loadtest/`.

## Justificativa

Uma rota pode parecer saudável isoladamente enquanto o worker ou agregados acumulam
inconsistências. O verificador usa o banco como fonte de verdade e só aprova o perfil
quando a fila foi drenada. As metas de p95 são aplicadas automaticamente ao perfil de
100 usuários.

## Teste

Medições locais de 03/09/2026:

```text
10 usuários, 30 s:  745 requisições, 25,07 req/s, 0 falhas,
                    p95 geral 32 ms, p99 180 ms, p95 recomendações 29 ms
50 usuários, 3 min: 18.600 requisições, 103,46 req/s, 0 falhas,
                    p95 geral 320 ms, p99 370 ms, p95 recomendações 330 ms
100 usuários, 5 min: 45.764 requisições, 152,62 req/s, 0 falhas,
                     p95 geral 470 ms, p99 590 ms, p95 recomendações 470 ms
```

Nos três perfis: contador de likes, contagem/média de avaliações, UNIQUE, deadlocks,
outbox pendente, stream pendente e dead-letter ficaram em zero. A meta do perfil de 100
usuários — p95 geral < 1 s e recomendações < 500 ms — foi atingida.

Antes da medição, o smoke de cinco usuários passou com 127 requisições e todas as
invariantes em zero. Também foram revistos `docs/architecture.md`,
`docs/communication.md`, `docs/concurrency.md`, `ROADMAP.md` e os AI logs: as descrições
agora correspondem a Redis Stream/outbox, recomendações materializadas e aos limites
single-node reais.

## Resultado

A Entrega 1 está fechada: os cinco fluxos do MVP, recomendação assíncrona, concorrência
local e carga sustentada têm evidência automatizada e documentada. O perfil final cumpriu
os critérios de latência e consistência estabelecidos para a máquina local.

## Aprendizado

O maior valor da carga foi validar a interação, não o número bruto de requests: leituras
de recomendação permaneceram precomputadas enquanto reviews acionavam o worker, e os
invariantes continuaram corretos. Isso não substitui ensaios de produção distribuída;
autenticação real, múltiplos nós e tolerância a falhas continuam explicitamente fora desta
entrega.
