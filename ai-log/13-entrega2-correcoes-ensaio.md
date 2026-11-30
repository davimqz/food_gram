# Entrega 2 — correções após o ensaio local

## Uso de IA

A IA executou o ensaio local do sistema, apontou quatro problemas e, a pedido da
equipe, escreveu as correções e os testes.

## Pedido (resumo)

Analisar e testar o projeto sem apagar dados e corrigir os erros encontrados.

## Sugestões aceitas e recusadas

| Situação | Sugestão | Justificativa |
|---|---|---|
| Aceito | As quatro correções listadas abaixo, cada uma com teste. | Os problemas foram reproduzidos no ensaio local. |

## Decisões e validação

| Problema observado | Correção |
|---|---|
| RabbitMQ falhou em 4 de 7 boots com volume novo (`.erlang.cookie: eacces`) | healthcheck executado como o usuário `rabbitmq` |
| Excluir usuário deixava contadores de avaliações e likes errados | desconto na mesma transação, com lock na linha do usuário |
| Avaliação concorrente com a exclusão do autor retornava erro 500 | inserção coberta pelo tratamento que responde 404 |
| Explicação do ranking destacava fatores sem dados | só fatores acima do neutro e popularidade apenas com avaliações |

Também foi corrigida a frase do roadmap sobre o benchmark, que contradizia os
eventos/s medidos.

Os testes novos falharam antes das correções e passaram depois. Foram executados a
suíte do backend, a integração com RabbitMQ, o teste ponta a ponta, a demonstração de
consistência com 8 usuários, o script de falha completo e o benchmark paralelo smoke.
O digest do conjunto completo permaneceu igual. O RabbitMQ subiu 12 vezes seguidas em
volume novo.

[Consistência](../docs/consistency.md) · [Arquitetura](../docs/architecture.md)
