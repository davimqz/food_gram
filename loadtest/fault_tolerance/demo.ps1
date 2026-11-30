param(
    [Parameter(Mandatory)]
    [ValidateSet('preparar', 'derrubar', 'estado', 'restaurar', 'parar')]
    [string]$Acao,
    [string]$Projeto = 'foodgram-apresentacao'
)

$ErrorActionPreference = 'Stop'
$raiz = (Resolve-Path "$PSScriptRoot\..\..").Path
$api = 'http://localhost:8000'
$env:FOODGRAM_POSTGRES_HOST_PORT = '55433'
$base = @('compose', '-p', $Projeto, '-f', "$raiz\infra\docker-compose.yml")
$comFalha = $base + @('-f', "$raiz\infra\docker-compose.fault-demo.yml")

function Invoke-Compose {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "docker $($args -join ' ') falhou" }
}

function Invoke-Silencioso {
    $ErrorActionPreference = 'Continue'
    $saida = & docker @args 2>&1
    if ($LASTEXITCODE -ne 0) { $saida | Write-Host; throw "docker $($args -join ' ') falhou" }
}

function Send-Json($caminho, $corpo) {
    Invoke-RestMethod -Method Post -Uri "$api$caminho" -ContentType 'application/json; charset=utf-8' -Body ($corpo | ConvertTo-Json)
}

function Get-Fila {
    $linha = & docker @base exec -T rabbitmq rabbitmqctl -q list_queues name messages_ready messages_unacknowledged consumers --no-table-headers |
        Where-Object { $_ -match '^foodgram\.recommendations\s' }
    $c = $linha -split '\s+'
    [pscustomobject]@{ Prontas = [int]$c[1]; SemAck = [int]$c[2]; Consumidores = [int]$c[3] }
}

filter Show-Tabela { Write-Host (($_ | Format-Table | Out-String).Trim() + "`n") }

function Wait-Fila($descricao, [scriptblock]$condicao, $segundos = 150) {
    $fim = (Get-Date).AddSeconds($segundos)
    do {
        $fila = Get-Fila
        if (& $condicao $fila) { return $fila }
        Start-Sleep -Seconds 1
    } while ((Get-Date) -lt $fim)
    throw "Tempo esgotado esperando: $descricao (prontas=$($fila.Prontas) semAck=$($fila.SemAck) consumidores=$($fila.Consumidores))"
}

function Get-UsuarioDemo($nome, $exibicao) {
    try { return Invoke-RestMethod "$api/users/by-username/$nome" }
    catch {
        return Send-Json '/users' @{ username = $nome; email = "$nome@example.com"; display_name = $exibicao; home_neighborhood = 'Boa Viagem' }
    }
}

function Initialize-Dados {
    $restaurantes = @(Invoke-RestMethod "$api/restaurants?limit=100" | ForEach-Object { $_ })
    if ($restaurantes.Count -eq 0) {
        $dados = @(
            @('Cantina do Porto', 'italiana', 2, 'Recife Antigo'),
            @('Sertão Cozinha', 'regional', 2, 'Boa Viagem'),
            @('Maré Alta', 'frutos do mar', 3, 'Boa Viagem'),
            @('Trattoria Aurora', 'italiana', 2, 'Boa Viagem'),
            @('Casa de Farinha', 'regional', 1, 'Casa Forte'),
            @('Sushi Capibaribe', 'japonesa', 3, 'Graças')
        )
        foreach ($d in $dados) {
            Send-Json '/restaurants' @{ name = $d[0]; cuisine = $d[1]; price_range = $d[2]; neighborhood = $d[3]; address = "Rua da Demonstração, $($d[3])" } | Out-Null
        }
        $restaurantes = @(Invoke-RestMethod "$api/restaurants?limit=100" | ForEach-Object { $_ })
    }
    Get-UsuarioDemo 'ana_demo' 'Ana Demo' | Out-Null
    $amiga = Get-UsuarioDemo 'amiga_demo' 'Amiga Demo'
    if (@(Invoke-RestMethod "$api/users/$($amiga.id)/reviews" | ForEach-Object { $_ }).Count -eq 0) {
        Send-Json '/reviews' @{ user_id = $amiga.id; restaurant_id = $restaurantes[1].id; rating = 5; text = 'Baião excelente' } | Out-Null
    }
}

function Send-Avaliacao {
    $usuario = Get-UsuarioDemo 'roteiro_demo' 'Roteiro Demo'
    $restaurante = @(Invoke-RestMethod "$api/restaurants" | ForEach-Object { $_ })[0]
    $review = Send-Json '/reviews' @{ user_id = $usuario.id; restaurant_id = $restaurante.id; rating = 4; text = 'Avaliação da demonstração' }
    [pscustomobject]@{ Id = $review.id; Restaurante = $restaurante.name }
}

function Write-Passo($numero, $titulo) {
    Write-Host "`nPASSO $numero de 4 - $titulo" -ForegroundColor Cyan
}

function Write-LogTecnico($linha) {
    Write-Host "       log: $linha" -ForegroundColor DarkGray
}

# Linhas do log de um servico sobre um job, sem os campos que so alongam a tela.
function Get-LinhasLog($servico, $job) {
    $padrao = "job_id=$([regex]::Escape($job))(\s|$)"
    & docker @base logs --no-color --timestamps --since 3m $servico 2>&1 |
        Select-String -Pattern $padrao |
        ForEach-Object {
            if ($_.Line -match '\s\S+T(\d\d:\d\d:\d\d\.\d{3})\S*\s+\S*?:(event=.*)$') {
                '{0}  {1}  {2}' -f $Matches[1], $servico, ($Matches[2] -replace ' (job_id|worker_id|duration_ms|attempt|seconds)=\S+', '')
            }
        }
}

function Confirm-Resultado($ok, $texto, $linha) {
    if ($ok) { Write-Host "  [OK]     $texto" -ForegroundColor Green }
    else { Write-Host "  [FALHOU] $texto" -ForegroundColor Red }
    if ($linha) { Write-LogTecnico $linha }
}

switch ($Acao) {
    'preparar' {
        $env:FOODGRAM_FAULT_DEMO_MODE = 'none'
        $env:FOODGRAM_FAULT_DEMO_SECONDS = '0'
        Invoke-Compose @base up --build -d --wait --wait-timeout 240
        Initialize-Dados
        $env:FOODGRAM_FAULT_DEMO_MODE = 'after_commit_before_ack'
        $env:FOODGRAM_FAULT_DEMO_SECONDS = '45'
        Invoke-Compose @comFalha up -d --no-deps --force-recreate worker worker-2
        Wait-Fila 'dois consumidores' { param($f) $f.Consumidores -eq 2 -and $f.Prontas -eq 0 -and $f.SemAck -eq 0 } | Out-Null
        Write-Host 'Aquecendo os dois consumidores (cerca de 1 minuto)...'
        Send-Avaliacao | Out-Null
        Send-Avaliacao | Out-Null
        Start-Sleep -Seconds 5
        Wait-Fila 'fila vazia' { param($f) $f.Prontas -eq 0 -and $f.SemAck -eq 0 } | Out-Null
        Write-Host "`nPRONTO para a demonstracao (pausa de 45 s antes do ACK ligada)." -ForegroundColor Green
    }
    'derrubar' {
        # Com dois jobs pausados o sobrevivente estaria ocupado e a reentrega atrasaria.
        Write-Host 'Conferindo se os 2 consumidores estão livres...'
        Wait-Fila 'consumidores livres' { param($f) $f.Consumidores -eq 2 -and $f.Prontas -eq 0 -and $f.SemAck -eq 0 } 100 | Out-Null

        Write-Passo 1 'Criando uma avaliação'
        $avaliacao = Send-Avaliacao
        Write-Host "  Avaliação $($avaliacao.Id) criada para $($avaliacao.Restaurante)."
        Write-Host '  A API salvou a nota e o aviso; o ranking será calculado por um consumidor.'

        $alvo = $null
        $fim = (Get-Date).AddSeconds(20)
        while (-not $alvo -and (Get-Date) -lt $fim) {
            foreach ($servico in 'worker', 'worker-2') {
                $ultima = & docker @base logs --no-color --since 45s $servico 2>&1 |
                    Select-String -Pattern 'event=(fault_hold|job_acked)' | Select-Object -Last 1
                if ($ultima -and $ultima.Line -match 'event=fault_hold .*job_id=(\S+)') {
                    $alvo = $servico
                    $job = $Matches[1]
                    break
                }
            }
            if (-not $alvo) { Start-Sleep -Milliseconds 500 }
        }
        if (-not $alvo) { throw 'Nenhum consumidor pausou. Rode demo.ps1 preparar para ligar a pausa.' }
        $outro = if ($alvo -eq 'worker') { 'worker-2' } else { 'worker' }

        Write-Passo 2 "O $alvo salvou o ranking, mas ainda não confirmou"
        $antes = Get-Fila
        Write-Host "  Fila: $($antes.SemAck) mensagem sem confirmação (ACK), $($antes.Consumidores) consumidores ligados."
        Get-LinhasLog $alvo $job | ForEach-Object { Write-LogTecnico $_ }

        Write-Passo 3 "Derrubando o $alvo de propósito"
        Write-Host "  O processo é encerrado à força, sem chance de enviar o ACK."
        Write-LogTecnico "docker compose kill -s KILL $alvo"
        Invoke-Silencioso @base kill -s KILL $alvo

        Write-Passo 4 "O $outro assume"
        $fim = (Get-Date).AddSeconds(90)
        do {
            $linhas = @(Get-LinhasLog $outro $job)
            $confirmou = $linhas -match 'event=job_acked'
            if (-not $confirmou) { Start-Sleep -Seconds 1 }
        } while (-not $confirmou -and (Get-Date) -lt $fim)

        $recebeu = @($linhas -match 'event=job_received .*redelivered=True')[0]
        $naoRepetiu = @($linhas -match 'event=job_committed processed=False')[0]
        $ack = @($linhas -match 'event=job_acked')[0]
        $registros = (& docker @base exec -T postgres psql -U foodgram -d foodgram -t -A -c "select count(*) from processed_jobs where job_id = '$job'" | Out-String).Trim()

        Confirm-Resultado ([bool]$recebeu) 'Recebeu a mesma mensagem de novo' $recebeu
        Confirm-Resultado ([bool]$naoRepetiu) 'Não calculou de novo, porque o resultado já estava salvo' $naoRepetiu
        Confirm-Resultado ([bool]$ack) 'Confirmou, e a mensagem saiu da fila' $ack
        Confirm-Resultado ($registros -eq '1') "No banco existe $registros registro desse trabalho" "processed_jobs: $job = $registros"

        Write-Host "`n  Religando o $alvo..."
        Invoke-Silencioso @base start $alvo
        $depois = Wait-Fila 'dois consumidores' { param($f) $f.Consumidores -eq 2 } 60
        Confirm-Resultado ($depois.Consumidores -eq 2 -and $depois.Prontas -eq 0 -and $depois.SemAck -eq 0) "$($depois.Consumidores) consumidores ligados e fila vazia" ''

        if ($recebeu -and $naoRepetiu -and $ack -and $registros -eq '1') {
            Write-Host "`nRESULTADO: o sistema se recuperou sem perder dados e sem repetir o trabalho.`n" -ForegroundColor Green
        }
        else {
            Write-Host "`nRESULTADO: a recuperação não foi confirmada. Veja os itens com [FALHOU].`n" -ForegroundColor Red
            exit 1
        }
    }
    'estado' {
        Invoke-Compose @base ps --format '{{.Service}}: {{.Status}}'
        Get-Fila | Show-Tabela
    }
    'restaurar' {
        $env:FOODGRAM_FAULT_DEMO_MODE = 'none'
        $env:FOODGRAM_FAULT_DEMO_SECONDS = '0'
        Invoke-Compose @comFalha up -d --no-deps --force-recreate worker worker-2
        Wait-Fila 'dois consumidores' { param($f) $f.Consumidores -eq 2 } | Show-Tabela
    }
    'parar' { Invoke-Compose @base stop }
}
