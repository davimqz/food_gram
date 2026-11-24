# Paralelismo do Recommendation Engine

## Decisão

O trecho de CPU do motor foi separado de acesso ao banco e persistência. O processo pai
carrega um snapshot imutável e serializável, divide os usuários em blocos, envia cada
bloco a um `ProcessPoolExecutor` e persiste o resultado consolidado em uma única
transação. O advisory lock continua protegendo a substituição global do ranking, mas não
serializa os processos que calculam scores dentro desse job.

Processos foram escolhidos em vez de threads porque o cálculo é Python CPU-bound e
threads não removem a contenção do GIL. Cada consumidor mantém um pool reutilizável para
evitar criar processos a cada mensagem. `RECOMMENDATION_PROCESS_COUNT` controla o
tamanho; o Compose usa 2 por consumidor. Esse padrão conservador evita que dois
consumidores, cada um com seu pool, ultrapassem facilmente a CPU disponível.

O caminho sequencial usa a mesma função pura. A entrada, critérios de desempate e saída
são iguais, permitindo comparar os resultados byte a byte por digest.

## Metodologia reproduzível

Comando:

```sh
make benchmark-recommendations
```

O script `loadtest/run_recommendation_benchmark.py` gera deterministicamente:

- 240 usuários;
- 600 restaurantes;
- 40 avaliações por usuário;
- processos 1, 2, 4, 8, 12 e 24;
- um aquecimento e cinco medições por configuração;
- mediana como tempo representativo;
- `speedup = T1 / Tp` e `eficiência = speedup / p`;
- SHA-256 da saída ordenada para provar equivalência;
- `cProfile` da execução sequencial.

Ambiente medido em 23/11/2026:

- Python 3.12.3;
- Linux 7.0.0-43-generic x86_64, glibc 2.39;
- 12 CPUs lógicas.

O smoke usado no CI executa um conjunto menor com 1 e 2 processos e exige igualdade da
saída, mas não usa tempo como gate por causa da variação normal de runners:

```sh
make benchmark-recommendations-smoke
```

## Resultado

Todas as configurações produziram o digest
`d11aec89671571a2213bc79a64bec95fd0b6d3e4923fbe55d91b11e2365207da`.

| Processos | Mínimo (s) | Mediana (s) | Máximo (s) | Speedup | Eficiência |
|---:|---:|---:|---:|---:|---:|
| 1 | 9,133 | 9,515 | 9,821 | 1,000x | 100,0% |
| 2 | 5,912 | 6,097 | 6,356 | 1,561x | 78,0% |
| 4 | 3,569 | 3,690 | 3,880 | 2,579x | 64,5% |
| 8 | 2,800 | 3,056 | 3,361 | 3,113x | 38,9% |
| 12 | 2,652 | 2,827 | 3,018 | 3,366x | 28,1% |
| 24 | 2,708 | 2,819 | 3,159 | 3,375x | 14,1% |

O melhor speedup mediano foi **3,375x**. Embora 24 processos tenha ficado 0,008 s à
frente de 12, essa diferença é irrelevante diante da dispersão; 12 já representa o
joelho da curva e 8 entrega quase todo o ganho com menos recursos.

## Perfil e limite de escala

O perfil sequencial registrou 67.747.202 chamadas em 28,805 s. Os maiores custos
cumulativos foram:

| Trecho | Tempo cumulativo |
|---|---:|
| `score_recommendation_chunk` | 28,805 s |
| `score_recommendations_from_snapshot` | 28,384 s |
| ordenações | 8,094 s |
| `restaurant_similarity` | 6,369 s |
| `statistics.fmean` | 3,074 s |

O ganho confirma que o score é CPU-bound. A eficiência cai porque o snapshot precisa
ser serializado para cada processo, os blocos têm custos diferentes, resultados são
reunidos no pai e ordenações/trechos sequenciais permanecem. Depois de ocupar as 12 CPUs
lógicas, 24 processos só acrescentam disputa de CPU e troca de contexto.

O benchmark isola intencionalmente o cálculo. Tempo de consulta, advisory lock,
persistência, RabbitMQ e latência HTTP são analisados na Etapa 8; por isso o critério
geral de benchmark permanece aberto no roadmap mesmo com o critério de paralelismo
concluído.
