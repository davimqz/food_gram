# Entrega 2 — paralelismo e consistência

## Uso de IA

A IA apoiou a análise de opções para acelerar o cálculo de recomendações,
a revisão das garantias de consistência e a preparação dos cenários de teste.

## Pedido (resumo)

Planejar o paralelismo do cálculo e verificar a consistência sob concorrência.

## Sugestões aceitas e recusadas

| Situação | Sugestão | Justificativa |
|---|---|---|
| Aceito | Usar processos no trecho intensivo em CPU. | Permite calcular usuários ao mesmo tempo, com saída equivalente à sequencial. |
| Recusado | Usar threads nesse cálculo. | O GIL limita o paralelismo de código Python puro. |
| Corrigido | Calcular a média a partir da soma exata das notas. | Um teste revelou desvio de arredondamento. |

## Decisões e validação

O cálculo passou a usar um pool de processos, com a leitura e a gravação no
consumidor principal. Essa separação permite comparar as versões sequencial e
paralela com os mesmos dados. A média das avaliações passou a usar a soma exata,
e o recálculo manteve o lock transacional para lidar com eventos concorrentes
ou fora de ordem.

O benchmark confirmou resultados equivalentes no cálculo sequencial e paralelo.
Testes de integração e execuções concorrentes verificaram os agregados e o
ranking final.

[Paralelismo](../docs/parallelism.md) · [Consistência](../docs/consistency.md)
