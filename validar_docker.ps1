# Windows PowerShell 5.1+ / PowerShell 7; execute na pasta do projeto.
param([switch]$SemCoveragePy)
$ErrorActionPreference = 'Stop'
if (Test-Path Variable:PSNativeCommandUseErrorActionPreference) { $PSNativeCommandUseErrorActionPreference = $false }
$Image = 'tabela-precos:v4.1.5'
Set-Location $PSScriptRoot
function Confirm-Exit([string]$Etapa, [int]$Esperado = 0) {
    if ($LASTEXITCODE -ne $Esperado) {
        throw "$Etapa : esperado $Esperado; recebido $LASTEXITCODE"
    }
}
docker info --format '{{.ServerVersion}}'
Confirm-Exit 'Docker Desktop / daemon'
$dev = if ($SemCoveragePy) {'0'} else {'1'}
$backend = if ($SemCoveragePy) {'trace'} else {'coverage'}
docker build --build-arg "INSTALL_DEV=$dev" -t $Image .
Confirm-Exit 'Build da imagem'
docker run --rm --entrypoint python $Image /app/verificar_usuario.py
Confirm-Exit 'Usuario nao root'
$dir = Join-Path $PSScriptRoot ('validacao_docker_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$mount = "type=bind,source=$dir,target=/dados"
# O medidor executa toda a suite, incluindo testes de integracao.
docker run --rm --network none --mount $mount --entrypoint python $Image /app/medir_cobertura.py --backend $backend --saida /dados/cobertura
Confirm-Exit 'Testes e cobertura'
docker run --rm --network none --mount $mount $Image --diagnostico --modo local --sem-env
Confirm-Exit 'Diagnostico'
if (@(Get-ChildItem (Join-Path $dir 'logs') -Filter '*.jsonl').Count -ne 1) { throw 'Diagnostico sem log no volume' }
docker run --rm --network none --mount $mount $Image /app/Case_IA_Tabela_de_Precos_Exemplo.pdf --modo local --sem-env --saida /dados/resultado --logs /dados/logs
Confirm-Exit 'Extracao real'
$audit = Get-Content (Join-Path $dir 'resultado/auditoria.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($audit.total_linhas -ne 105) { throw 'Quantidade diferente de 105' }
$log = Join-Path $dir ('logs/' + $audit.log)
$last = Get-Content $log -Encoding UTF8 | Select-Object -Last 1 | ConvertFrom-Json
if ($last.run_id -ne $audit.run_id -or $last.status -ne 'sucesso') { throw 'Log de sucesso divergente' }
docker run --rm --network none --mount $mount $Image /dados/inexistente.pdf --modo local --sem-env --saida /dados/falha --logs /dados/logs_falha
Confirm-Exit 'Falha de entrada esperada' 2
if (Test-Path (Join-Path $dir 'falha')) { throw 'Pasta parcial indevida' }
$failureLog = @(Get-ChildItem (Join-Path $dir 'logs_falha') -Filter '*.jsonl')
if ($failureLog.Count -ne 1) { throw 'Esperado um log de falha' }
$last = Get-Content $failureLog[0].FullName -Encoding UTF8 | Select-Object -Last 1 | ConvertFrom-Json
if ($last.status -ne 'falha' -or $last.codigo_saida -ne 2) { throw 'Log de falha divergente' }
Write-Host "VALIDACAO CONCLUIDA: $dir"
