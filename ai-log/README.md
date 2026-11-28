# ai-log

## Contexto da disciplina

> Ao longo do semestre, cada equipe vai projetar, construir e evoluir um sistema
> distribuído completo, simulando o ciclo de vida real de um produto — do design ao
> deploy com tolerância a falhas.
>
> **Entrega 1**: Arquitetura, protótipo single-node com concorrência local.
>
> Cada milestone exige também um diário de uso de IA (prompts relevantes, decisões
> aceitas/rejeitadas e justificativa) — a IA é copiloto, não substituta: a equipe deve
> dominar e explicar qualquer trecho do projeto.
>
> As rubricas de avaliação de cada milestone serão publicadas junto com o material da
> respectiva aula.

O [roadmap](../ROADMAP.md) cobre as duas entregas. Os registros 01–09 acompanham
o protótipo single-node e a concorrência local da Entrega 1. Os registros 10–12
cobrem a mensageria, o paralelismo, a consistência, a recuperação de consumidores
e o benchmark distribuído da Entrega 2.

## Convenção

Os registros da [Entrega 2](../ROADMAP.md#entrega-2--sistema-distribuído--comunicação-assíncrona--paralelismo)
resumem o uso de IA por tema, com as decisões adotadas e links para as evidências:

- [Arquitetura e mensageria](10-entrega2-arquitetura-mensageria.md)
- [Paralelismo e consistência](11-entrega2-paralelismo-consistencia.md)
- [Tolerância a falhas e benchmark](12-entrega2-falhas-benchmark.md)
- [Correções após o ensaio local](13-entrega2-correcoes-ensaio.md)

Os registros da Entrega 1 seguem o formato original, com um arquivo numerado por
etapa relevante e os seguintes campos:

| Campo | Descrição |
|---|---|
| Objetivo | O que estava sendo desenvolvido |
| Prompt | Pergunta relevante enviada à IA |
| Resposta | Resumo da sugestão recebida |
| Alterações | O que foi mantido, o que foi rejeitado e o que foi modificado |
| Justificativa | Por que aceitou ou rejeitou cada parte |
| Teste | Como a solução foi validada |
| Resultado | Resultado observado |
| Aprendizado | O que a equipe passou a entender/dominar depois disso |

O ponto não é registrar "o que a IA escreveu" — é registrar a decisão da equipe em cima
do que a IA sugeriu, porque isso é o que a rubrica de IA copiloto avalia.
