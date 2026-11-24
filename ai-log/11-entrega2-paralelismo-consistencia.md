# Entrega 2 — paralelismo e consistência

Data: 23/11/2026

## Contexto e prompts

Pedidos do usuário que orientaram esta etapa:

- “lets get main and check where we are in the roadmap”;
- “let check what stages of entrega 2 are done and update de roadmap before we move on”;
- “Lets plan stage 5 and 6”;
- “is the plan following the rubric and specificaions”;
- “add the plan to pesonaldocs folder and start implemanting the plan”;
- “Lets start implemanting it”.

A IA revisou `personaldocs/Entrega2.md`, o roadmap, a arquitetura e o código antes de
propor o plano. O plano aprovado foi salvo em
`../personaldocs/PLANO_ETAPAS_5_6.md`.

## Sugestões aceitas

### Isolar o cálculo puro em snapshot

Aceita porque permite:

- serialização segura entre processos;
- comparação sequencial/paralela da mesma função;
- manter sessão SQLAlchemy e escrita no processo pai;
- testes determinísticos sem banco.

### Usar processos e pool persistente

Aceita porque a carga medida é CPU-bound. O pool usa contexto `spawn` e é reutilizado
pelo consumidor. O tamanho é configurável e o padrão no Compose ficou em dois processos
por consumidor, evitando superalocação num host pequeno.

### Provar equivalência por digest

Aceita para impedir que um speedup esconda mudanças de resultado. Todos os tamanhos de
pool do benchmark completo produziram o mesmo SHA-256.

### Guardar `rating_sum` inteiro

Aceita após um teste expor deriva real: uma sequência de 20 avaliações terminava em
2,92 ao reconstruir a soma a partir da média arredondada, em vez do valor correto 2,95.
A soma exata tornou a média recomputável e recebeu constraints e migração com backfill.

### Recalcular o estado atual para eventos atrasados

Mantida a decisão existente. Como o payload não contém um ranking antigo, o evento fora
de ordem só repete a recomputação sob lock. Um teste de integração envia os eventos em
ordem inversa para comprovar que o ranking não regride.

## Sugestões rejeitadas ou adiadas

### Tratar múltiplos consumidores como paralelismo suficiente

Rejeitada. Eles distribuem mensagens, mas o rubric exige acelerar um trecho pesado de
CPU e comparar com a versão sequencial.

### Usar threads para o score

Rejeitada. O perfil mostrou trabalho CPU-bound em Python; processos oferecem paralelismo
real, enquanto threads continuariam limitadas pelo GIL nesse trecho.

### Adicionar versão de ranking nesta etapa

Adiada. O recálculo do estado confirmado sob advisory lock já impede regressão por
evento atrasado. Versionamento permitiria outra estratégia de concorrência, mas exigiria
mais schema e protocolo sem melhorar a garantia exigida agora.

### Marcar o critério geral de benchmark como concluído

Rejeitada. A medição da Etapa 5 cobre speedup de CPU, ambiente, repetições e perfil, mas
a Etapa 8 ainda exige latência, throughput, backlog e comparação de cargas/workers da
arquitetura completa.

## Correções durante a implementação

- O primeiro cálculo de média ainda reconstruía a soma pela média decimal; foi
  substituído por `rating_sum` exato.
- `fork` em processo com bibliotecas assíncronas produziu aviso; o pool passou a usar
  contexto `spawn`.
- O Compose v1 local não conseguia recriar containers antigos com Docker Engine 29
  (`ContainerConfig`). Foram removidos somente os quatro containers de aplicação
  encerrados; PostgreSQL, RabbitMQ e volumes permaneceram intactos.
- A documentação não marcou Etapa 8 nem tolerância a falhas como concluídas sem a
  evidência específica.

## Validação observada

- 27 testes unitários aprovados;
- 51 testes de backend/PostgreSQL aprovados;
- 6 testes de integração RabbitMQ/PostgreSQL aprovados;
- Ruff e mypy aprovados;
- migração e backfill conferidos em banco dedicado;
- benchmark completo: melhor mediana 3,375x e digests iguais;
- consistência distribuída: smoke aprovado e 5/5 repetições de 50 usuários aprovadas.

Todo resultado sugerido pela IA foi conferido por teste ou medição antes de atualizar o
roadmap. A equipe ainda deve revisar o diff e saber explicar snapshot, pool de processos,
idempotência, advisory lock e consistência eventual antes da apresentação.
