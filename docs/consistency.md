# Modelo e demonstração de consistência

## Modelo escolhido

| Dado | Modelo | Mecanismo e invariante |
|---|---|---|
| Reviews | Forte no PostgreSQL | review, soma, contagem e outbox são confirmados na mesma transação |
| Média do restaurante | Forte no PostgreSQL | `rating_sum` e `rating_count` inteiros são atualizados atomicamente; média deriva dessa razão |
| Likes | Forte no PostgreSQL | `UNIQUE(user_id, restaurant_id)` e incremento atômico; repetição não duplica |
| Follows | Forte no PostgreSQL | chave única e operação idempotente |
| Outbox | Forte no PostgreSQL | evento existe se e somente se a mutação correspondente foi confirmada |
| Entrega AMQP | Ao menos uma vez | publisher confirm, mensagem persistente, ACK após commit, retry e DLQ |
| Efeito do job | Idempotente | `processed_jobs.job_id` único na mesma transação do ranking |
| Recomendações | Eventual | API aceita a review antes de o ranking derivado ser recalculado |

Não se promete transação distribuída nem execução exatamente uma vez. A duplicação é
possível entre a confirmação do RabbitMQ e o commit da outbox e também quando um worker
cai antes do ACK. A identidade estável do job converte essa entrega ao menos uma vez em
efeito idempotente.

## Conflitos tratados

### Média exata sob concorrência

Guardar apenas a média arredondada e usá-la no próximo cálculo acumula erro. O schema
agora guarda `rating_sum` inteiro, incrementado junto de `rating_count`:

```text
nova_soma = rating_sum + rating
nova_contagem = rating_count + 1
rating_avg = nova_soma / nova_contagem
```

As constraints garantem `rating_sum >= rating_count` e
`rating_sum <= rating_count * 5`. A migração recompõe soma, contagem e média a partir
das reviews existentes. Uma sequência de 20 notas que fazia o algoritmo arredondado
antigo terminar em 2,92 agora termina no valor exato 2,95.

### Exclusão de usuário

A exclusão bloqueia a linha do usuário (`SELECT ... FOR UPDATE`), desconta as notas e
os likes dele dos contadores de cada restaurante e remove as linhas em cascata, tudo na
mesma transação. Avaliações e likes simultâneos desse usuário esperam o lock e recebem
404. O ranking dos demais usuários só reflete a exclusão no próximo recálculo, disparado
por uma nova avaliação. Bancos em que usuários foram excluídos antes desta correção
mantêm os contadores antigos, pois não há migração de reparo.

### Eventos fora de ordem

O evento não transporta um ranking pronto. Sob um advisory lock transacional, qualquer
evento aceito carrega novamente o estado confirmado atual e recompõe todo o ranking.
Assim, processar o evento mais novo antes do antigo só provoca uma recomputação
redundante; o evento antigo não possui um snapshot velho para restaurar.

O teste de integração publica deliberadamente os eventos em ordem inversa contra
RabbitMQ e PostgreSQL reais, verifica que ambos são registrados em `processed_jobs` e
que o ranking final não regride.

## Demonstração distribuída

Pré-condição: o Compose principal em execução, com API, publicador, RabbitMQ, PostgreSQL
e dois consumidores.

```sh
make consistency-smoke
make consistency-demo
```

`loadtest/run_consistency_demo.py` cria dados identificados e, pela API real:

1. dispara likes de usuários diferentes e repetições do mesmo usuário;
2. dispara follows repetidos;
3. envia reviews simultâneas para o mesmo restaurante;
4. espera outbox e filas principal/DLQ drenarem;
5. consulta o PostgreSQL e compara o ranking persistido à função sequencial de referência;
6. remove somente os dados identificados da execução.

O smoke de 8 usuários roda no CI. A demonstração local de 23/11/2026 usou 50 usuários e
cinco repetições. Todas foram aprovadas:

| Invariante por repetição | Esperado | Observado nas 5 repetições |
|---|---:|---:|
| linhas de like / contador | 50 / 50 | 50 / 50 |
| follow repetido | 1 linha | 1 linha |
| reviews | 50 | 50 |
| soma das notas | 149 | 149 |
| média | 2,98 | 2,98 |
| eventos pendentes na outbox | 0 | 0 |
| jobs processados | 50 | 50 |
| mensagens prontas / em voo | 0 / 0 | 0 / 0 |
| DLQ | 0 | 0 |
| consumidores conectados | 2 | 2 |
| ranking | referência sequencial | igual |

O resultado demonstra simultaneidade real entre a API, PostgreSQL, publicador, RabbitMQ
e consumidores, não somente chamadas diretas à função. Os testes automatizados
complementares cobrem:

- concorrência de reviews e média sem deriva;
- constraints de `rating_sum`;
- igualdade exata entre score sequencial e paralelo;
- evento mais novo seguido do antigo;
- duplicata, redelivery, retry, DLQ e rollback da outbox.

## Limites

O advisory lock é global: protege a substituição do ranking e simplifica a prova de
correção, mas limita jobs simultâneos. O paralelismo da Etapa 5 ocorre dentro de um job.
Uma evolução futura pode usar versões de snapshot e troca atômica por versão para
permitir mais jobs concorrentes, mas aumenta a complexidade sem necessidade para o
volume acadêmico atual.

O teste prova o estado final após a drenagem; durante o intervalo entre o commit da
review e o worker, `GET /recommendations` pode retornar o ranking anterior. Esse atraso
é esperado pelo modelo eventual e deve ser apresentado como tal.
