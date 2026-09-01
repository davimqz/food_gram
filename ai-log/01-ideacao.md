# 01 — Ideação

## Objetivo

Fechar a ideia do produto e a arquitetura inicial antes de escrever qualquer linha de
código, já pensando nos critérios da disciplina (arquitetura, concorrência, comunicação,
protótipo concorrente, diário de uso de IA).

## Prompt

Pedi ajuda para estruturar a ideação de uma rede social gastronômica com recomendação
personalizada — inspirada em Letterboxd/Beli, mas para restaurantes — cobrindo produto,
arquitetura, concorrência e como isso mapeia pros critérios de avaliação da disciplina.

## Resposta (resumo)

A sugestão foi separar o problema em blocos: (1) o produto em si — avaliação, diário,
listas, rede social, Taste Profile e recomendação explicável; (2) uma arquitetura simples
de 4 camadas (Next.js → FastAPI → Postgres, com Redis + workers pro que pode ser
assíncrono); (3) mapear onde a concorrência real aparece (likes, reviews, feed, ranking,
recomendação) e qual técnica resolve cada caso; (4) como IA entra só como camada de
explicação em cima de um recommendation engine determinístico, não como o motor de
decisão.

## Alterações

Escopo do MVP cortado para 5 fluxos (criar usuário, avaliar restaurante, seguir/curtir,
feed, recomendação) em vez de tentar cobrir listas/Taste Match/compatibilidade entre
usuários já na primeira versão — essas ficam como evolução depois que o núcleo estiver
rodando e testado sob carga.

## Justificativa

O escopo original da ideação (seção "Relação com os Critérios da Atividade", mais abaixo)
foi um chute de rubrica feito antes de saber a estrutura real da disciplina — na prática o
projeto é entregue em milestones ao longo do semestre (cada um com rubrica própria,
publicada junto com a aula), não em uma nota só no final. A Entrega 1 é especificamente
**arquitetura + protótipo single-node com concorrência local** — distribuição, deploy e
tolerância a falhas são entregas futuras. Por isso vale mais fechar bem os 5 fluxos do MVP
rodando num nó só, com concorrência local demonstrada, do que adiantar trabalho de uma
entrega que ainda nem teve a rubrica publicada.

## Teste

Ainda não aplicável — esta etapa é só de planejamento. Documento completo da ideação
ficou salvo junto com este log (ver seção abaixo) para servir de referência ao longo do
projeto.

## Resultado

Documento de escopo, arquitetura e roadmap por etapas fechado (`ROADMAP.md`,
`docs/architecture.md`, `docs/concurrency.md`, `docs/communication.md`).

## Aprendizado

O ponto mais importante da conversa foi separar responsabilidade: recomendação é
determinística (Recommendation Engine com pesos definidos), IA generativa só traduz o
resultado em linguagem natural. Isso evita depender de LLM pra decisão de produto e deixa
o sistema de recomendação auditável — importante pra explicar o "porquê" de cada nota.

---

## Documento original de ideação

> Conteúdo completo trazido do brainstorm inicial, mantido como referência histórica.

# Projeto — Rede Social Gastronômica com Recomendação Personalizada

## 1. Visão Geral

A proposta é desenvolver uma **rede social voltada para restaurantes**, inspirada em plataformas como **Letterboxd** e **Beli**.

O aplicativo permitirá que usuários:

- Avaliem restaurantes.
- Criem um histórico pessoal de visitas.
- Criem listas de restaurantes.
- Sigam outros usuários.
- Curtam e comentem avaliações.
- Descubram novos restaurantes.
- Recebam recomendações personalizadas.
- Construam automaticamente um perfil gastronômico baseado no próprio comportamento.

A principal diferença em relação a plataformas como Google Maps ou TripAdvisor será o foco em:

> "Qual restaurante você provavelmente vai gostar?"

em vez de apenas:

> "Qual é o restaurante mais bem avaliado?"

O sistema combinará **rede social**, **histórico individual**, **preferências gastronômicas** e **recomendação personalizada**.

## 2. Ciclo Principal do Produto

```text
Descobrir → Visitar → Avaliar → Compartilhar → Sistema aprende o gosto → Recomendar melhor
```

## 3. Perfil Gastronômico (Taste Profile)

Construído automaticamente a partir de: restaurantes avaliados, notas, categorias
preferidas, faixa de preço, regiões frequentadas, restaurantes salvos, listas criadas,
curtidas e avaliações de pessoas com gosto semelhante.

## 4. Sistema de Avaliação

Nota geral (0–5) + critérios opcionais (comida, ambiente, serviço, custo-benefício) +
comentário, pratos favoritos, tags, fotos e data da visita.

## 5. Diário Gastronômico

Histórico pessoal de visitas, no espírito do diário do Letterboxd: frequência, evolução
de preferências, favoritos e categorias mais consumidas.

## 6. Listas

Listas públicas, privadas ou compartilhadas ("Melhores japoneses de Recife", "Restaurantes
até R$100", etc.), com curtidas de outros usuários.

## 7. Rede Social

Seguir pessoas, curtir/comentar avaliações, feed de atividade de amigos, compartilhar
listas, descobrir usuários com gosto parecido.

## 8. Compatibilidade Entre Usuários

Score de compatibilidade gastronômica entre dois usuários, considerando restaurantes em
comum, diferença de notas, categorias favoritas, faixa de preço e regiões frequentadas.
Usuários com alta compatibilidade pesam mais na recomendação.

## 9. Taste Match

Ao ver um restaurante, o usuário enxerga o quanto pessoas parecidas com ele gostaram
dele, com explicação em linguagem natural ("3 pessoas com gosto semelhante ao seu
avaliaram muito bem este restaurante").

## 10. Sistema de Recomendação

Recommendation Engine próprio (não depende de LLM): histórico de avaliações →
preferências → restaurantes salvos → localização → faixa de preço → avaliações de
usuários semelhantes → score final.

## 11. Recommendation Score (fórmula inicial)

```text
30% compatibilidade gastronômica
25% avaliações de usuários semelhantes
20% histórico do usuário
10% localização
10% faixa de preço
 5% popularidade
```

## 12. Uso de Inteligência Artificial

A LLM não decide qual restaurante recomendar — ela só traduz o resultado do
Recommendation Engine em explicação legível, descrições e interpretação de pedidos em
linguagem natural (ex.: "japonês tranquilo para date, até R$200, perto de Boa Viagem" →
filtros estruturados).

## 13–14. Arquitetura e Tecnologias

```text
Next.js (frontend) → REST/JSON → FastAPI (backend) → PostgreSQL
                                       ↓
                                  Redis Queue → Workers (feed, ranking, recomendação)
```

| Tecnologia | Responsabilidade | Justificativa |
|---|---|---|
| Next.js / React | Interface | Bom suporte a apps web modernas e componentes |
| FastAPI | Backend/API | Async/await nativo, boa produtividade em Python |
| PostgreSQL | Banco de dados | Transações, consistência, constraints |
| Redis | Fila/cache | Processamento assíncrono rápido |
| Python Workers | Processamento pesado | Recomendação, ranking, feed |
| Docker Compose | Infra local | Tudo roda numa máquina só |
| pytest | Testes | Unitário e integração |
| Locust | Teste de carga | Simulação de usuários simultâneos |

Ambiente inteiro roda em uma máquina, via Docker Compose.

## 15–18. Comunicação Entre Componentes

- **Frontend ↔ Backend**: REST + JSON (`GET /restaurants`, `POST /reviews`,
  `POST /restaurants/{id}/like`, `GET /users/{id}/feed`, `GET /recommendations`).
- **Backend ↔ Banco**: PostgreSQL — transações, integridade referencial, constraints.
- **Backend ↔ Workers**: tarefas que não bloqueiam a resposta ao usuário vão para uma
  fila Redis (recálculo de feed, ranking, recomendação).
- **Síncronas**: criar avaliação, consultar restaurante, curtir, seguir, salvar, criar
  lista. **Assíncronas**: recalcular ranking, atualizar perfil/recomendações/feed,
  calcular similaridade entre usuários, notificações.

## 19–22. Concorrência

| Situação | Problema possível | Estratégia |
|---|---|---|
| Duas avaliações simultâneas | média incorreta | transaction |
| Muitos likes simultâneos | contador incorreto | operação atômica (`likes = likes + 1`) |
| Clique duplo em like | duplicação | UNIQUE constraint |
| Atualização do feed | eventos fora de ordem | fila |
| Ranking sendo recalculado | dados inconsistentes | transaction/snapshot |
| Muitos pedidos de recomendação | sobrecarga | worker pool |
| Atualizações simultâneas de perfil | lost update | optimistic locking |
| Mesmo job executado duas vezes | duplicação | idempotency key |

Demonstração planejada: versão insegura de likes concorrentes (ex. 100 requisições
simultâneas resultando em menos de 100 likes) vs. versão corrigida com `UPDATE ... SET
likes = likes + 1`, além de paralelizar buscas independentes (preferências, amigos,
restaurantes) na hora de montar uma recomendação em vez de serializar essas consultas.

## 23. Protótipo Inicial (MVP acadêmico)

1. Criar usuário.
2. Avaliar restaurante.
3. Seguir usuários e curtir avaliações.
4. Visualizar feed social.
5. Receber recomendações personalizadas.

## 24–25. Execução Local e Testes de Carga

Tudo local via Docker Compose (`frontend:3000`, `backend:8000`, `postgres:5432`,
`redis:6379`, worker). Testes de carga com Locust simulando centenas de usuários
simultâneos fazendo avaliações, likes, leituras, recomendações, listas e feed — medindo
requests/s, latência (p95/p99), falhas, race conditions e deadlocks.

## 26. Organização dos Módulos

```text
APP
 ├── SOCIAL (follow/like, feed, comments)
 ├── RESTAURANTES (search, review, lists)
 └── PERFIL (taste profile, history, preferences)
        ↓
  RECOMMENDATION ENGINE (user similarity + restaurant similarity)
```

Transversais: concorrência, banco, fila, API, testes, observabilidade.

## 27–31. Critérios da Disciplina

| Critério | Peso | Como o projeto atende |
|---|---:|---|
| Arquitetura e escolha de ferramentas | 4 pts | Diagrama, responsabilidade de cada componente, justificativa por tecnologia (`docs/architecture.md`) |
| Concorrência | 4 pts | Casos mapeados + técnicas aplicadas (`docs/concurrency.md`) |
| Comunicação | 4 pts | REST/JSON síncrono + fila assíncrona, justificado (`docs/communication.md`) |
| Protótipo concorrente | 4 pts | Docker Compose local + Locust, 0 race conditions/deadlocks como meta |
| Diário de uso de IA | 4 pts | Esta pasta (`ai-log/`), uma entrada por etapa do `ROADMAP.md` |

## 32–33. Escopo Inicial e Objetivo Final

MVP: avaliações, diário, listas, seguidores, feed, likes, perfil gastronômico, taste
match e recomendação — com recomendação explicável como diferencial central, testado sob
carga e documentado etapa por etapa (roadmap em `ROADMAP.md`).
