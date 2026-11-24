# Comunicação entre componentes

## Contratos HTTP preservados

Next.js usa REST/JSON para cadastro e identificação, restaurantes, reviews/diário,
follow/like/feed e leitura de recomendações. Mutações continuam em Server Actions;
o navegador não recebe credenciais do banco nem do broker. O login continua sendo
seleção de identidade, sem senha.

## Pipeline principal — outbox PostgreSQL + RabbitMQ

1. `POST /reviews` grava review, agregado do restaurante e `OutboxEvent` na mesma
   transação. A resposta não espera RabbitMQ nem o cálculo de recomendações.
2. `python -m app.worker.publisher` busca eventos pendentes com `FOR UPDATE SKIP LOCKED`.
3. Publica JSON persistente em `foodgram.recommendations`, uma fila durável, usando
   `publisher_confirms=True`, `mandatory=True` e timeout. Falha, NACK, mensagem sem
   destino ou confirmação ausente não permitem marcar o evento como enviado.
4. Após a confirmação do broker, o publicador grava `published_at` e faz commit.
5. `python -m app.worker.consumer` recebe sem ACK automático, com prefetch 1.
6. `process_job` adquire o lock transacional existente e insere o job idempotente;
   recalcula e persiste o ranking, fazendo commit antes de retornar.
7. O consumidor envia o ACK. Uma entrega repetida encontra o job já processado e
   é confirmada sem repetir as alterações.

### Contrato do evento v1

```json
{
  "schema_version": "1",
  "event_type": "review.created",
  "event_id": "123",
  "job_id": "review.created:123",
  "attempt": "0"
}
```

Todos os campos são strings, preservando a compatibilidade com o relay Redis.
`event_id` é a chave da outbox; `job_id` deriva dessa chave e não pode mudar no retry.
O consumidor consulta o estado atual do PostgreSQL, portanto não depende de transportar
uma cópia dos dados pessoais ou das avaliações na mensagem. `last_error` pode ser
acrescentado em tentativas posteriores e contém somente o nome da exceção.

### Retry, dead-letter e recuperação

Falha de processamento faz rollback no banco. O consumidor incrementa `attempt` e
republica na fila principal; a quinta falha, por padrão, segue para a fila durável
`foodgram.recommendations.dead`. O ACK do original só ocorre depois da confirmação da
republicação. A DLQ é encaminhada explicitamente pela aplicação com confirmação; não
há dependência de um dead-letter exchange com encaminhamento sem confirmação.

Mensagens inválidas vão diretamente para a DLQ com corpo original e cabeçalho
`last_error=invalid_event`. Se a republicação ou o ACK falharem, o processo fecha a
conexão e reconecta; mensagens sem ACK retornam à fila. Cancelamento também não envia
ACK. Retry de aplicação tem limite; falhas de conexão aguardam dois segundos entre
reconexões, sem consumir esse limite nem descartar eventos da outbox.

As filas e mensagens persistem no volume do RabbitMQ. Isso permite reinício do broker,
mas não protege contra exclusão do volume nem perda física do único host.

## Compatibilidade Redis

O Compose legado e `python -m app.worker.recommendations` mantêm o caminho anterior.
Os novos comandos separados também suportam `RECOMMENDATION_BROKER=redis`. Não há
fallback automático entre brokers: ele poderia deixar eventos em duas filas diferentes.
Para trocar uma instalação existente, drene o broker antigo antes de parar seus workers;
veja [execution.md](execution.md). Os scripts históricos da Entrega 1 continuam
inspecionando Redis e usam o Compose legado; o benchmark da Entrega 2 usa RabbitMQ,
banco isolado e validação própria, documentados em [benchmark.md](benchmark.md).
