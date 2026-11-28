# Arquitetura

## Entrega 2 — serviços separados e RabbitMQ

O Compose principal usa RabbitMQ; a referência Redis da Entrega 1 permanece em
`infra/docker-compose.legacy.yml`. Os contratos HTTP e pesos da recomendação foram
preservados. O schema acrescenta a soma exata das avaliações.

```mermaid
flowchart LR
    Browser[Navegador] --> Frontend[Next.js / Server Actions]
    Frontend -->|REST JSON| API[FastAPI]
    API -->|transação: review + outbox| DB[(PostgreSQL)]
    DB -->|eventos pendentes / SKIP LOCKED| Publisher[Publicador da outbox]
    Publisher -->|mensagem persistente / publisher confirm| Broker[(RabbitMQ / fila durável)]
    Broker -->|entrega da mensagem| W1[Consumidor 1]
    Broker -->|entrega da mensagem| W2[Consumidor 2]
    W1 -->|snapshot por blocos| P1[Pool de processos CPU]
    W2 -->|snapshot por blocos| P2[Pool de processos CPU]
    P1 -->|scores| W1
    P2 -->|scores| W2
    W1 -->|ranking + processed_jobs / commit| DB
    W2 -->|ranking + processed_jobs / commit| DB
    W1 -->|ACK após commit| Broker
    W2 -->|ACK após commit| Broker
    W1 -->|retry confirmado ou DLQ| Broker
    W2 -->|retry confirmado ou DLQ| Broker
    Migration[Alembic / execução única] --> DB
```

### Responsabilidades e cinco fluxos

| Fluxo | Caminho e responsabilidade |
|---|---|
| Cadastro e identificação | Next.js → FastAPI → usuários no PostgreSQL. Identidade de demonstração, sem autenticação real. |
| Restaurantes | Next.js → FastAPI → PostgreSQL; leitura e CRUD mantém o contrato existente. |
| Reviews e diário | API grava review, agregado e outbox na mesma transação; diário lê PostgreSQL. |
| Follow, like e feed | API mantém constraints e incrementos atômicos; feed é consulta SQL síncrona. |
| Recomendações | Publicador lê outbox; RabbitMQ distribui eventos; consumidores persistem ranking; API lê a visão derivada. |

- **Interface/API:** separação entre apresentação e regras transacionais; a interface
  acessa o backend pela rede interna do Compose.
- **Banco:** fonte de verdade única, com volume persistente. Não criar bancos por serviço
  nesta etapa evita transações distribuídas desnecessárias.
- **Publicador:** processo independente; indisponibilidade do broker não impede a API
  de gravar reviews. Não há publicação AMQP dentro da requisição HTTP.
- **Broker:** armazenamento e distribuição de mensagens; confirmação de publicação,
  filas duráveis e volume persistente substituem o Redis no caminho principal.
- **Dois consumidores:** processos independentes compartilham uma fila, com um job em
  voo por processo. Uma mensagem não é transmitida para os dois ao mesmo tempo. Dentro
  de cada job, um pool persistente divide o score de usuários entre processos de CPU;
  banco, lock e persistência ficam no consumidor pai.
- **Migrações:** serviço `migrate` termina com sucesso antes de API, publicador e workers.
  O comando inicial não depende de Python instalado no host.

### Consistência, duplicação e limites

Review, contador e outbox possuem atomicidade no PostgreSQL. Publicar e marcar a outbox
não formam uma transação distribuída: a confirmação vem antes do commit, portanto uma
queda nessa janela pode duplicar mensagens. `processed_jobs.job_id` usa a identidade
estável `review.created:<event_id>` e é gravado na mesma transação do ranking. O ACK vem
somente depois desse commit. A garantia é entrega **ao menos uma vez**, com efeitos
idempotentes, e não execução exatamente uma vez.

Cada evento recalcula o estado confirmado atual. O advisory lock global impede
substituições simultâneas de rankings, enquanto o cálculo puro ocorre em paralelo dentro
do job. Um evento atrasado não traz um snapshot antigo e, portanto, não consegue
restaurar ranking obsoleto. O ranking continua sendo uma visão de consistência eventual.

Reviews, likes, follows e outbox têm consistência forte no PostgreSQL. A média deriva
de `rating_sum / rating_count`, ambos atualizados atomicamente, para não acumular
arredondamento. Ver [consistency.md](consistency.md) e
[parallelism.md](parallelism.md).

O Compose continua em um único host e o RabbitMQ tem um único nó. Há persistência e
reconexão, mas não há alta disponibilidade do broker ou do banco. A queda real de um
consumidor e o benchmark completo estão registrados em
[fault-tolerance.md](fault-tolerance.md) e [benchmark.md](benchmark.md). Veja
[execution.md](execution.md) para reprodução e migração da instalação Redis.

## Referência histórica — Entrega 1


## Visão geral (Entrega 1 — single-node)

```text
                 ┌────────────────────┐
                 │      Next.js       │
                 │      Frontend      │
                 └─────────┬──────────┘
                           │
                      REST / JSON
                           │
                 ┌─────────▼──────────┐
                 │      FastAPI       │
                 │      Backend       │
                 └─────────┬──────────┘
                           │ SQL + outbox
                  ┌────────▼─────────┐
                  │   PostgreSQL     │
                  └────────┬─────────┘
                           │ lê eventos pendentes
                    ┌──────▼──────────┐
                    │ Relay do worker │
                    └──────┬──────────┘
                           │ XADD
                    ┌──────▼───────┐
                    │ Redis Stream │
                    └──────┬───────┘
                           │ consumer group
                    ┌──────▼────────────┐
                    │ Consumer do worker │
                    │ recomendações v1   │
                    └──────┬────────────┘
                           │ persiste
                           └──► PostgreSQL
```

Tudo isso roda em uma máquina só via Docker Compose legado (`infra/docker-compose.legacy.yml`) — não há
nenhuma distribuição real ainda. É intencional: a Entrega 1 é sobre provar que a
arquitetura e a concorrência local funcionam antes de espalhar isso em mais de um nó.

Os riscos e limitações conhecidos estão consolidados em [`risks.md`](risks.md), incluindo
a identidade de demonstração, o gargalo potencial de recomputação global e os limites
dos testes locais.

## Por que cada peça

- **Next.js**: só precisa consumir REST e renderizar telas simples (lista, avaliação,
  feed, recomendações). Não tem nenhum requisito que justifique algo mais pesado.
- **FastAPI**: async/await nativo atende o I/O do banco e mantém rotas HTTP pequenas;
  o trabalho de recomendação fica no processo worker, fora da requisição.
- **PostgreSQL**: o domínio é fundamentalmente relacional (usuário → avaliação →
  restaurante, follows, likes) e precisa de transação e constraint de verdade — não dá
  pra garantir "sem like duplicado" ou relações íntegras. Reviews repetidas são válidas
  porque representam visitas distintas.
- **Redis**: Redis Stream carrega o evento de recomendação após a outbox PostgreSQL; não
  é fonte de verdade do domínio.
- **Workers Python**: processo separado do backend pra job pesado não competir com
  requisição HTTP pelo mesmo processo/CPU.
- **Docker Compose**: única forma sensata de rodar Postgres + Redis + backend + frontend
  + worker todos juntos numa máquina de desenvolvimento sem instalar cada um manualmente.

## Módulos (lógicos, não pastas)

```text
                    APP
                     │
       ┌─────────────┼─────────────┐
       │             │             │
    SOCIAL       RESTAURANTES    PERFIL
  follow/like      search/       taste profile
  feed/comments    review/lists  history/preferences
       │             │             │
       └─────────────┼─────────────┘
                     │
             RECOMMENDATION ENGINE
                     │
          user similarity + restaurant similarity
                     │
              Recommendations
```

## Recommendation Engine (v1, determinístico)

```text
Recommendation Score =
  30% compatibilidade gastronômica
  25% avaliações de usuários semelhantes
  20% histórico do usuário
  10% localização
  10% faixa de preço
   5% popularidade
```

Todos os fatores são normalizados entre 0 e 1. Sinais pessoais indisponíveis recebem
0,5 neutro; assim cold start é ordenado principalmente pelo fator Bayesiano de
popularidade. Restaurantes já avaliados são excluídos e empates usam o menor ID para
produzir sempre a mesma ordem.

A explicação cita até dois fatores de maior contribuição, apenas entre os que ficam
acima do neutro. A popularidade só é citada quando o restaurante tem avaliações. Sem
nenhum fator nessas condições, o texto informa que ainda não há dados suficientes.

Depois de `POST /reviews`, uma outbox transacional publica `review.created` no Redis
Stream. O worker recalcula os 20 primeiros para todos os usuários e armazena score,
fatores, contribuições e explicação. `GET /recommendations` só lê esse materializado e
informa `pending` até existir uma execução, inclusive distinguindo ranking pronto vazio.

A LLM (quando entrar, não é prioridade da Entrega 1) só traduz esse score em explicação —
nunca decide o score. Isso mantém a recomendação auditável: dá pra apontar exatamente por
que um restaurante teve nota alta.

## Rotas principais (REST)

```http
GET  /restaurants
GET  /restaurants/{id}
POST /reviews
POST /restaurants/{id}/like
POST /follow
GET  /users/{id}/feed
GET  /recommendations
```
