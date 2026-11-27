# Entrega 2 — tolerância a falhas e benchmark distribuído

## Uso de IA

A IA apoiou o planejamento da demonstração de recuperação, a definição dos
cenários de carga e a organização dos resultados.

## Decisões e validação

As demonstrações usaram ambientes isolados e pontos de pausa controlados para
derrubar um consumidor durante o trabalho. Foram preservados a persistência de
mensagens, as confirmações e o tratamento de entregas repetidas.

Os testes verificaram a recuperação em dois momentos do processamento. Cada
cenário terminou com um único efeito registrado para o evento. O benchmark
comparou cargas e configurações de consumidores, com 40 rodadas válidas.
Os logs, dados e gráficos estão nas páginas abaixo.

[Tolerância a falhas](../docs/fault-tolerance.md) · [Benchmark distribuído](../docs/benchmark.md)
