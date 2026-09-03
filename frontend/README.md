# frontend

Interface mínima do food_gram em Next.js App Router. A identidade por username é apenas
uma conveniência da demonstração local: não existe senha nem autenticação real.

## Desenvolvimento

Requer Node.js 22+ e o backend em `http://localhost:8000`.

```bash
npm install
BACKEND_INTERNAL_URL=http://localhost:8000 npm run dev
```

Acesse `http://localhost:3000`. Rode `npm run verify` para lint, tipos, testes e build;
`npm run test:e2e` executa o fluxo completo com Playwright e exige backend, Redis e o
worker para validar também a recomendação eventual.
