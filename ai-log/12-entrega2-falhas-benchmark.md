# Entrega 2 — tolerância a falhas e benchmark distribuído

Data: 23/11/2026

## Contexto e prompts

O usuário pediu o planejamento das etapas 7 e 8, sugeriu uma possível cópia sem
proteções e autorizou a implementação do plano final. A decisão aprovada foi preservar
integralmente as proteções e criar apenas fault injection temporário, limitado e
desativado por padrão. O plano foi salvo em
`../personaldocs/PLANO_ETAPAS_7_8.md`.

## Sugestões aceitas

- Compose isolado, banco e portas próprios para demonstração e benchmark.
- Pausas `before_process` e `after_commit_before_ack` sem alterar ACK/transação.
- `SIGKILL` no container exato identificado por log e mensagem sem ACK.
- Nomes de conexão RabbitMQ e logs estruturados de recebimento, commit, ACK e redelivery.
- Benchmark balanceado de oito cenários e cinco repetições, com dataset determinístico.
- Critérios funcionais como gate; desempenho é medição, não aprovação/reprovação.
- Smoke real de kill/recovery e benchmark no job distribuído do CI.

## Sugestão rejeitada

Não foi criada versão insegura do consumidor. Ela enfraqueceria precisamente as
garantias que a rubrica pede demonstrar e poderia confundir artefato acadêmico com
configuração utilizável. A janela controlada antes do ACK torna a falha determinística
sem remover idempotência, persistência ou retry.

## Correções durante a implementação

- RabbitMQ Management pode omitir contadores zerados; o coletor passou a interpretar
  campos ausentes como zero.
- A primeira leitura da mensagem sem ACK ocorria antes da atualização periódica das
  estatísticas; o executor passou a esperar explicitamente o valor exato 1.
- O progresso do benchmark foi tornado explícito por cenário/repetição para auditar a
  execução de 40 rodadas.
- O coletor usa a chave `Aggregated` produzida pelo CSV do Locust.

## Validação observada

- 31 testes unitários focados aprovados;
- smoke real de `SIGKILL` aprovado;
- demonstração completa nos dois pontos de falha aprovada;
- benchmark smoke aprovado;
- benchmark completo: 40/40 rodadas válidas, oito cenários com 5/5 resultados;
- zero falhas inesperadas, inconsistências, deadlocks ou mensagens em DLQ;
- evidências brutas, resumo, tabelas e gráficos publicados.

A equipe deve saber explicar entrega ao menos uma vez, janela pós-commit/pré-ACK,
idempotência por `job_id`, advisory lock global e por que speedup do cálculo isolado
não implica ganho sistêmico no mesmo host.
