# Emissor NFS-e ENTHUS - UNICO script de inicializacao (Windows PowerShell 5.1 e PowerShell 7).
# Mantenha este arquivo somente em ASCII: o PowerShell 5.1 le .ps1 sem BOM como ANSI.
#
# Uso:
#   .\_start.ps1                              PRODUCAO   (Docker, http://localhost:8081, notas com VALOR FISCAL)
#   .\_start.ps1 -Ambiente homologacao        HOMOLOGACAO (Docker, http://localhost:8080, producao restrita)
#   .\_start.ps1 status | logs | stop | backup   [-Ambiente homologacao]
#   .\_start.ps1 atualizar                    backup + rebuild com o codigo atual + migracoes + health  [-Ambiente homologacao]
#                                             PRODUCAO: ABORTA (sem tocar em nada) se o codigo desta pasta tiver uma migracao do banco
#                                             mais nova que a do banco; para aplica-la de proposito: atualizar -AceitarMigracao
#   .\_start.ps1 -Dev                         DESENVOLVIMENTO local (venv + uvicorn --reload + Vite, SQLite de teste)
# Opcoes: -NoBrowser (nao abre o navegador)  -NoPause (nao segura a janela em caso de erro)
#
# Sem argumentos => sobe em modo PRODUCAO.
# Docker: liga o Docker Desktop se o engine nao responder e so declara sucesso quando
#         /api/health confirma o ambiente (nfse_env). Configuracao em .env.prod / .env.
# Dev:    portas locais (API 8007, Vite 5180); aborta se a porta estiver ocupada
#         e confere que o proxy /api do Vite chega a ESTA API.
# Erros:  mostram a causa, ficam em logs\start.log e seguram a janela (exceto com -NoPause).
param(
    [Parameter(Position = 0)][ValidateSet("start", "stop", "status", "logs", "backup", "atualizar")][string]$Acao = "start",
    [ValidateSet("producao", "homologacao")][string]$Ambiente = "producao",
    [switch]$Dev,
    [switch]$NoBrowser,
    [switch]$NoPause,
    [switch]$AceitarMigracao,
    [int]$DevApiPort = 8007,
    [int]$DevWebPort = 5180,
    [int]$DockerWaitSec = 180,
    [int]$HealthWaitSec = 180
)
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

$LogDir = Join-Path $Root "logs"
$LogFile = Join-Path $LogDir "start.log"
$Modo = if ($Dev) { "dev" } else { $Ambiente }

# Instalacoes Docker (mesmo docker-compose; projeto, .env e volumes separados).
$Instalacoes = @{
    producao    = @{ Projeto = "nfse-enthus-prod"; EnvFile = ".env.prod"; PortaPadrao = 8081; BackupDir = "backups/producao" }
    homologacao = @{ Projeto = "nfse-enthus"; EnvFile = ".env"; PortaPadrao = 8080; BackupDir = "backups/homologacao" }
}

function Write-Log([string]$Msg) {
    try {
        if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir | Out-Null }
        $line = "{0} [{1}/{2}] {3}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Modo, $Acao, $Msg
        Add-Content -Path $LogFile -Value $line
    } catch { }
}

# Executa um programa externo sem que o stderr (progresso do docker/pip) vire erro terminante
# no PowerShell 5.1. Devolve SOMENTE o exit code; a saida vai direto para a tela.
function Invoke-Exe {
    param([string]$Exe, [string[]]$ExeArgs, [switch]$Quiet)
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        if ($Quiet) { & $Exe @ExeArgs *> $null } else { & $Exe @ExeArgs | Out-Host }
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $old
    }
}

function Invoke-Checked([string]$Desc, [string]$Exe, [string[]]$ExeArgs) {
    if ((Invoke-Exe -Exe $Exe -ExeArgs $ExeArgs) -ne 0) { throw "$Desc falhou (veja as mensagens acima)." }
}

function Get-EnvValue([string]$File, [string]$Key, [string]$Default) {
    foreach ($line in (Get-Content $File)) {
        if ($line -match "^\s*$Key\s*=(.*)$") { $v = $Matches[1].Trim(); if ($v) { return $v } }
    }
    return $Default
}

# Revisao do banco (alembic) lida do postgres do projeto; "" se nao foi possivel ler. Somente leitura.
function Get-DbRevision([string[]]$ComposeArgs, [string]$User, [string]$Db) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & docker @ComposeArgs exec -T postgres psql -U $User -d $Db -At -c "select version_num from alembic_version" 2>$null
        if ($LASTEXITCODE -ne 0) { return "" }
        return (($out | Out-String).Trim())
    } catch {
        return ""
    } finally {
        $ErrorActionPreference = $old
    }
}

# Migracao mais nova do CODIGO desta pasta, se for diferente da revisao gravada no banco; senao $null.
function Get-MigracaoPendente([string]$VersionsDir, [string]$DbRevision) {
    $files = @(Get-ChildItem -Path $VersionsDir -Filter "*.py" -File | Where-Object { $_.Name -match '^\d{4}_' } | Sort-Object Name)
    if ($files.Count -eq 0) { return $null }
    $head = $files[$files.Count - 1].Name.Substring(0, 4)
    if ($head -ne $DbRevision) { return $head }
    return $null
}

function Test-DockerEngine {
    return ((Invoke-Exe -Exe "docker" -ExeArgs @("info", "--format", "{{.ServerVersion}}") -Quiet) -eq 0)
}

function Start-DockerEngine {
    if (Test-DockerEngine) { return }
    Write-Host "Docker nao esta respondendo. Iniciando o Docker Desktop..." -ForegroundColor Yellow
    Write-Log "docker engine offline; iniciando Docker Desktop"
    $exe = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
    if (-not (Test-Path $exe)) {
        throw "Docker Desktop nao encontrado em '$exe'. Abra o Docker Desktop manualmente e tente de novo."
    }
    Start-Process -FilePath $exe | Out-Null
    $t0 = Get-Date
    while (-not (Test-DockerEngine)) {
        if (((Get-Date) - $t0).TotalSeconds -ge $DockerWaitSec) {
            throw "O Docker nao respondeu em $DockerWaitSec s. Abra o Docker Desktop, aguarde 'Engine running' e tente de novo."
        }
        Write-Host "." -NoNewline
        Start-Sleep -Seconds 3
    }
    Write-Host ""
    Write-Host "Docker pronto." -ForegroundColor Green
}

function Assert-DockerEngine {
    if (-not (Test-DockerEngine)) { throw "O Docker nao esta respondendo. Abra o Docker Desktop e tente de novo." }
}

# Espera /api/health responder status=ok. Com $Esperado, exige nfse_env igual; sem ele, exige
# apenas que a resposta seja DESTA aplicacao (tem nfse_env).
function Wait-Health([string]$HealthUrl, [string]$Esperado) {
    $t0 = Get-Date
    while ($true) {
        $h = $null
        try { $h = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 5 -UseBasicParsing } catch { }
        if ($h -and $h.status -eq "ok") {
            if (-not $h.nfse_env) { throw "$HealthUrl respondeu, mas NAO e o Emissor NFS-e (outra aplicacao na porta?)." }
            if ($Esperado -and $h.nfse_env -ne $Esperado) {
                throw "ATENCAO: $HealthUrl respondeu nfse_env='$($h.nfse_env)' (esperado '$Esperado')."
            }
            return $h
        }
        if (((Get-Date) - $t0).TotalSeconds -ge $HealthWaitSec) {
            throw "Sem resposta em $HealthUrl apos $HealthWaitSec s. Diagnostico: .\_start.ps1 logs"
        }
        Start-Sleep -Seconds 3
    }
}

function Assert-PortFree([int]$Port, [string]$Nome) {
    $busy = $false
    $c = New-Object System.Net.Sockets.TcpClient
    try {
        $iar = $c.BeginConnect("127.0.0.1", $Port, $null, $null)
        $busy = $iar.AsyncWaitHandle.WaitOne(300) -and $c.Connected
    } catch { } finally { $c.Close() }
    if (-not $busy) { return }
    $dono = "outro processo"
    try {
        $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop | Select-Object -First 1
        $proc = Get-Process -Id $conn.OwningProcess -ErrorAction Stop
        $dono = "{0} (PID {1})" -f $proc.ProcessName, $proc.Id
    } catch { }
    throw "A porta $Port ($Nome) ja esta em uso por $dono. Feche-o ou use -DevApiPort/-DevWebPort com outra porta."
}

function Start-Docker {
    $cfg = $Instalacoes[$Ambiente]
    $envFile = $cfg.EnvFile
    if (-not (Test-Path $envFile)) { throw "$envFile nao encontrado em $Root." }
    $porta = Get-EnvValue $envFile "HTTP_PORT" ([string]$cfg.PortaPadrao)
    $url = "http://localhost:$porta"
    $P = @("compose", "-p", $cfg.Projeto, "--env-file", $envFile, "-f", "docker-compose.yml", "-f", "docker-compose.sefin.yml")

    $backup = {
        $env:COMPOSE_PROJECT_NAME = $cfg.Projeto
        $env:COMPOSE_FILE = "docker-compose.yml;docker-compose.sefin.yml"
        $env:COMPOSE_ENV_FILES = $envFile
        $env:POSTGRES_DB = Get-EnvValue $envFile "POSTGRES_DB" "nfse"
        $env:POSTGRES_USER = Get-EnvValue $envFile "POSTGRES_USER" "nfse"
        Invoke-Checked "backup" "C:\Program Files\Git\bin\bash.exe" @("scripts/backup.sh", $cfg.BackupDir)
        Write-Log "backup ok em $($cfg.BackupDir)"
    }

    switch ($Acao) {
        { $_ -in @("start", "atualizar") } {
            # Pasta dos certificados das demais empresas (multi-emitente): criada aqui para o Docker nao cria-la como root.
            if (-not (Test-Path "secrets\emitentes")) { [void](New-Item -ItemType Directory -Path "secrets\emitentes") }
            foreach ($s in @("secrets\nfse_cert.pfx", "secrets\nfse_cert_password")) {
                if (-not (Test-Path $s)) { throw "Arquivo ausente: $s (certificado A1 e senha)." }
            }
            Start-DockerEngine
            if ($Ambiente -eq "producao") {
                Write-Host "== PRODUCAO - notas com VALOR FISCAL ($($cfg.Projeto))" -ForegroundColor Red
            } else {
                Write-Host "== HOMOLOGACAO - producao restrita, sem valor fiscal ($($cfg.Projeto))" -ForegroundColor Cyan
            }
            if ($Acao -eq "atualizar" -and $Ambiente -eq "producao") {
                if ($AceitarMigracao) {
                    Write-Host "AVISO: -AceitarMigracao - migracoes pendentes serao aplicadas na PRODUCAO (o backup e feito antes)." -ForegroundColor Yellow
                } else {
                    # Trava: este script nunca aplica uma migracao do banco de PRODUCAO sem pedido explicito.
                    # So sobe o postgres (nao mexe no backend/frontend) para ler a revisao do banco.
                    Invoke-Checked "docker compose up postgres" "docker" ($P + @("up", "-d", "--no-build", "postgres"))
                    $pgUser = Get-EnvValue $envFile "POSTGRES_USER" "nfse"
                    $pgDb = Get-EnvValue $envFile "POSTGRES_DB" "nfse"
                    $dbRev = ""
                    for ($i = 0; ($i -lt 20) -and (-not $dbRev); $i++) {
                        $dbRev = Get-DbRevision $P $pgUser $pgDb
                        if (-not $dbRev) { Start-Sleep -Seconds 2 }
                    }
                    if (-not $dbRev) {
                        throw "Nao foi possivel ler a revisao do banco de producao. NADA foi alterado. (Instalacao nova? use -AceitarMigracao.)"
                    }
                    $pend = Get-MigracaoPendente (Join-Path $Root "backend\alembic\versions") $dbRev
                    if ($pend) {
                        Write-Log "atualizar bloqueado: codigo=$pend banco=$dbRev"
                        throw ("ATUALIZACAO BLOQUEADA (nada foi alterado): o codigo desta pasta tem a migracao '$pend' do banco, " +
                            "mas a producao esta na revisao '$dbRev'. Isto aplicaria uma migracao na PRODUCAO. " +
                            "Se e de proposito, siga docs\IMPLANTACAO_V040.md e rode: .\_start.ps1 atualizar -AceitarMigracao . " +
                            "Para atualizar sem migracao, volte o codigo para a versao em uso (ex.: git checkout v0.3.2).")
                    }
                }
            }
            if ($Acao -eq "atualizar") {
                # Backup ANTES de trocar as imagens: a subida do backend aplica as migracoes (alembic upgrade head).
                # O backup roda dentro dos containers, entao a versao ATUAL precisa estar no ar (sem rebuild).
                Write-Host "== Subindo a versao atual para o backup" -ForegroundColor Cyan
                Invoke-Checked "docker compose up (versao atual)" "docker" ($P + @("up", "-d", "--no-build"))
                [void](Wait-Health "$url/api/health" $Ambiente)
                Write-Host "== Backup antes da atualizacao" -ForegroundColor Cyan
                & $backup
                Write-Host "== Rebuild das imagens com o codigo atual" -ForegroundColor Cyan
                Invoke-Checked "docker compose up --build" "docker" ($P + @("up", "-d", "--build"))
            } else {
                Invoke-Checked "docker compose up" "docker" ($P + @("up", "-d"))
            }
            Write-Host "Aguardando $url/api/health ..." -ForegroundColor Cyan
            $h = Wait-Health "$url/api/health" $Ambiente
            $cor = if ($Ambiente -eq "producao") { "Red" } else { "Green" }
            Write-Host ("No ar: {0}  (nfse_env={1}, versao {2}, leiaute DPS {3})" -f $url, $h.nfse_env, $h.version, $h.dps_layout) -ForegroundColor $cor
            Write-Log ("ok: {0} nfse_env={1}" -f $url, $h.nfse_env)
            if (-not $NoBrowser) { Start-Process $url }
        }
        "stop" {
            if (-not (Test-DockerEngine)) { Write-Host "Docker desligado: nada a parar."; return }
            Invoke-Checked "docker compose stop" "docker" ($P + @("stop"))
            Write-Log "stack parada"
        }
        "status" {
            Assert-DockerEngine
            [void](Invoke-Exe -Exe "docker" -ExeArgs ($P + @("ps")))
            try {
                $h = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 5 -UseBasicParsing
                Write-Host ("health {0}: status={1} nfse_env={2} versao={3}" -f $url, $h.status, $h.nfse_env, $h.version) -ForegroundColor Green
            } catch {
                Write-Host "health: sem resposta em $url/api/health" -ForegroundColor Yellow
            }
        }
        "logs" {
            Assert-DockerEngine
            [void](Invoke-Exe -Exe "docker" -ExeArgs ($P + @("logs", "-f", "--tail", "100", "backend")))
        }
        "backup" {
            Assert-DockerEngine
            & $backup
        }
    }
}

function Start-Dev {
    if ($Acao -ne "start") { throw "No modo -Dev so existe 'start'. Para parar, feche as janelas do backend e do frontend." }
    $Backend = Join-Path $Root "backend"
    $Frontend = Join-Path $Root "frontend"
    $api = "http://127.0.0.1:$DevApiPort"
    $web = "http://127.0.0.1:$DevWebPort"

    Write-Host "== DESENVOLVIMENTO local (SQLite de teste, provedor conforme backend\.env)" -ForegroundColor Yellow
    Assert-PortFree $DevApiPort "API"
    Assert-PortFree $DevWebPort "Vite"

    Write-Host "== Backend" -ForegroundColor Cyan
    Set-Location $Backend
    if (-not (Test-Path ".venv")) { Invoke-Checked "criacao da venv" "py" @("-3.12", "-m", "venv", ".venv") }
    Invoke-Checked "pip install" ".\.venv\Scripts\python.exe" @("-m", "pip", "install", "-q", "-r", "requirements-dev.txt")
    if (-not (Test-Path ".env")) {
        Copy-Item "..\.env.example" ".env"
        Add-Content ".env" "`nAPP_ENV=dev`nDATABASE_URL=sqlite:///./nfse_dev.db`nCORS_ORIGINS=$web"
        Write-Host "backend\.env criado a partir do .env.example - revise ADMIN_EMAIL/ADMIN_PASSWORD." -ForegroundColor Yellow
    }
    $env:PYTHONPATH = "."
    Invoke-Checked "alembic upgrade" ".\.venv\Scripts\alembic.exe" @("upgrade", "head")
    $clientes = Join-Path $Root "Dados\Clientes.xlsx"
    $boot = @("-m", "app.cli", "bootstrap")
    if (Test-Path $clientes) { $boot += @("--clients", $clientes) }
    Invoke-Checked "bootstrap" ".\.venv\Scripts\python.exe" $boot
    $apiCmd = "Set-Location '$Backend'; `$env:PYTHONPATH='.'; .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port $DevApiPort --reload"
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $apiCmd

    Write-Host "== Frontend" -ForegroundColor Cyan
    Set-Location $Frontend
    if (-not (Test-Path "node_modules")) { Invoke-Checked "npm install" "npm" @("install") }
    $webCmd = "Set-Location '$Frontend'; `$env:VITE_PROXY_TARGET='$api'; npm run dev -- --port $DevWebPort --strictPort"
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $webCmd
    Set-Location $Root

    Write-Host "Aguardando $api/api/health e o proxy do Vite ..." -ForegroundColor Cyan
    [void](Wait-Health "$api/api/health" "")
    [void](Wait-Health "$web/api/health" "")
    Write-Host "Backend:  $api/api/docs" -ForegroundColor Green
    Write-Host "Frontend: $web" -ForegroundColor Green
    Write-Log "ok: api=$api web=$web"
    if (-not $NoBrowser) { Start-Process $web }
}

$exitCode = 0
try {
    if ($Dev) { Start-Dev } else { Start-Docker }
} catch {
    $exitCode = 1
    Write-Host ""
    Write-Host ("ERRO: {0}" -f $_.Exception.Message) -ForegroundColor Red
    Write-Log ("ERRO: {0}" -f $_.Exception.Message)
    if (-not $NoPause) {
        try { [void](Read-Host "Pressione Enter para fechar") } catch { }
    }
}
Set-Location $Root
exit $exitCode
