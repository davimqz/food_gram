# 06 — Frontend mínimo

## Objetivo

Etapa 6 do `ROADMAP.md`: construir um frontend Next.js funcional para identidade de
demonstração, lista/detalhe de restaurantes, avaliação, like, follow e feed, integrado ao
backend real e executável no Docker Compose.

## Prompt

Executar o plano das etapas 5–9 aplicando práticas atuais de Next.js, testes e segurança,
com verificação completa e registro das decisões no AI-log antes de fechar a etapa.

## Resposta / decisões

- **App Router + TypeScript estrito**: leituras acontecem em Server Components e
  mutações em Server Actions. Componentes cliente existem apenas onde
  `useActionState` é necessário.
- **Backend apenas no servidor**: `BACKEND_INTERNAL_URL` não usa prefixo `NEXT_PUBLIC`.
  O navegador conversa com o Next.js e o Next.js chama FastAPI, evitando expor detalhes
  internos e configurar CORS nesta entrega.
- **Identidade demo em cookie HttpOnly/SameSite**: o cookie melhora o limite entre
  browser e servidor, mas a tela e a documentação deixam claro que username sem senha
  não é autenticação.
- **Dados dinâmicos sem cache**: consultas ao backend usam `cache: "no-store"`; Server
  Actions revalidam as páginas afetadas depois de review, like ou follow.
- **Container standalone e não-root**: o build usa `output: "standalone"` e o runtime
  executa como usuário `nextjs`.

## Alterações

- Criado frontend Next.js 16.3.4/React 19.2.8 com páginas de login, restaurantes,
  detalhe/avaliação e feed, além de error boundary, 404, loading e healthcheck.
- Criados formulários acessíveis com feedback de pendência/erro e navegação responsiva.
- Adicionados Vitest/Testing Library, Playwright, ESLint, TypeScript e auditoria npm.
- Adicionados Dockerfile multi-stage, serviço frontend no Compose, targets Make e jobs
  de frontend/E2E no GitHub Actions.

## Justificativa

Server Components evitam waterfalls e JavaScript cliente para leituras simples. Server
Actions mantêm mutações e a URL interna do backend no servidor. O cookie de identidade
serve apenas ao protótipo acadêmico escolhido no planejamento; qualquer implantação
pública exigiria autenticação real e autorização no FastAPI.

Durante a verificação, ESLint 10.9.1 foi testado porque satisfazia o peer range declarado
por `eslint-config-next`, mas `eslint-plugin-react` falhou em runtime. A versão foi
revertida para ESLint 9.39.1, que executa corretamente; o aviso de fim de suporte fica
registrado para atualização assim que o plugin compatível estiver disponível.

## Teste

Executado em Node 22 dentro de container:

```text
eslint: passou
tsc --noEmit: passou
vitest: 1 arquivo / 1 teste passou
next build: passou, 7 rotas dinâmicas compiladas
npm audit --omit=dev --audit-level=high: 0 vulnerabilidades
build Docker multi-stage: passou
imagem final: usuário nextjs, porta 3000
```

Teste Playwright contra Next.js + FastAPI + PostgreSQL reais:

```text
signup -> lista -> detalhe -> review -> like -> feed -> follow
1 passed in 1.7s
GET frontend /api/health: {"status":"ok"}
GET backend /health: {"status":"ok"}
```

O workflow do GitHub Actions também foi validado como YAML. O Compose local permanece
afetado pela incompatibilidade já registrada entre `docker-compose` 1.29 e Docker 29;
as duas imagens foram iniciadas diretamente na mesma rede para o teste E2E.

## Resultado

Os fluxos das etapas 3–6 podem ser usados pela interface e o navegador conclui o ciclo
social completo contra o banco real. O frontend tem build reproduzível, healthcheck e
runtime sem privilégios de root.

## Aprendizado

Manter o acesso ao FastAPI no lado servidor simplificou a rede e reduziu superfície
exposta. A verificação mostrou também que um peer range permissivo não garante
compatibilidade real: executar o linter foi necessário para detectar a quebra do ESLint
10, e a decisão de pin foi baseada em comportamento observado.
