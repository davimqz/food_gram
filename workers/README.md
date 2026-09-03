# workers

O processo separado de recomendação usa a mesma imagem Python do backend e é iniciado
com `python -m app.worker.recommendations`. O código está em
`backend/app/worker/recommendations.py` para compartilhar modelos e engine sem duplicar
pacotes; o serviço `worker` do Compose executa relay da outbox e consumidor Redis Stream
concorrentemente.

Semântica operacional:

- eventos `review.created` são publicados pela outbox no stream;
- até quatro mensagens são processadas em paralelo por processo;
- `processed_jobs.job_id` torna entregas repetidas idempotentes;
- a confirmação (`XACK`) só ocorre depois do commit no PostgreSQL;
- após cinco falhas, a mensagem segue para `foodgram:recommendations:dead`;
- mensagens pendentes há 60 segundos são recuperadas com `XAUTOCLAIM`.
