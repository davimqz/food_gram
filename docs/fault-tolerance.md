# Tolerância a falhas — Etapa 7

## Estratégia

A demonstração usa um projeto Compose isolado, banco `foodgram_fault_demo`, volumes e
portas próprios. Nenhuma proteção foi removida: ACK manual, mensagens persistentes,
publisher confirms, transações, retry, DLQ e idempotência permanecem ativos.

O único recurso de demonstração é uma pausa limitada e desativada por padrão:

- `before_process`: pausa depois do recebimento e antes da transação;
- `after_commit_before_ack`: pausa depois do commit e antes do ACK;
- `none`: padrão seguro, sem pausa.

O executor espera duas conexões, cria uma review, identifica pelo log o container que
mantém exatamente uma mensagem sem ACK e envia `SIGKILL` somente a ele. O segundo
consumidor deve receber a mensagem novamente. Depois, o executor reinicia o processo
morto e exige novamente dois consumidores conectados.

## Execução

```sh
make fault-tolerance-smoke  # pré-processamento, evidência temporária
make fault-tolerance-demo   # os dois pontos de falha, evidência versionada
```

O projeto precisa começar com `foodgram-fault-` e o script se recusa a usar outro
banco. O Compose principal não é interrompido.

## Demonstração guiada (PowerShell)

`loadtest/fault_tolerance/demo.ps1` mostra o cenário pós-commit/pré-ACK em quatro
passos, com a explicação em português, a linha técnica do log embaixo de cada item e o
resultado conferido (`[OK]` ou `[FALHOU]`). Usa um projeto Compose próprio
(`foodgram-apresentacao`) e as portas padrão da interface, da API e do RabbitMQ.

```powershell
.\loadtest\fault_tolerance\demo.ps1 preparar
```

```powershell
.\loadtest\fault_tolerance\demo.ps1 derrubar
```

```powershell
.\loadtest\fault_tolerance\demo.ps1 parar
```

## Resultado medido em 23/11/2026

| Ponto do kill | Antes do kill | Redelivery | Estado final |
|---|---|---|---|
| antes do processamento | 1 sem ACK, 0 jobs | sobrevivente processou | 1 job, ranking pronto, 2 consumidores |
| pós-commit/pré-ACK | 1 sem ACK, 1 job | sobrevivente reconheceu duplicata | 1 job, ranking inalterado, 2 consumidores |

Nos dois cenários:

- a outbox estava publicada;
- a fila principal terminou com zero mensagens prontas e zero sem ACK;
- a DLQ terminou vazia;
- existia exatamente um `processed_job`;
- não havia recomendação duplicada;
- o candidato esperado apareceu no ranking;
- o log do sobrevivente registrou `redelivered=True`;
- o consumidor morto voltou e o broker registrou dois consumidores.

O resultado completo foi `approved`. Logs de publicador/workers e snapshots
antes, durante, após redelivery e após recuperação estão em
[`docs/evidence/stage7/latest`](evidence/stage7/latest).

## Interpretação e limites

A queda antes do commit prova que uma mensagem não confirmada retorna à fila e é
processada por outro consumidor. A queda depois do commit prova a idempotência: o
redelivery encontra o `job_id` já gravado e envia ACK sem repetir efeitos.

A API continuou disponível durante a queda; somente a atualização eventual do ranking
ficou temporariamente atrasada. O teste não prova alta disponibilidade do RabbitMQ,
PostgreSQL ou host, que continuam sendo instâncias únicas.
