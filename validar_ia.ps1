# Smoke test REAL e opt-in: envia SOMENTE o PDF sintético do projeto ao LLM.
# Configure a chave e autorizacao no .env privado antes de executar.
$ErrorActionPreference = 'Stop'
if (Test-Path Variable:PSNativeCommandUseErrorActionPreference) { $PSNativeCommandUseErrorActionPreference = $false }
Set-Location $PSScriptRoot
$envFile = Join-Path $PSScriptRoot '.env'
if (-not (Test-Path -LiteralPath $envFile -PathType Leaf)) { throw 'Crie .env a partir de .env.example e configure a chave e autorizacao.' }
$Image = 'tabela-precos:v4.1.5'
$dir = Join-Path $PSScriptRoot ('validacao_ia_' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $dir | Out-Null
$mount = "type=bind,source=$dir,target=/dados"
# --env-file injeta as variaveis sem inserir a chave no comando ou na imagem.
docker run --rm --mount $mount --env-file $envFile $Image /app/fixtures/fornecedor_sintetico.pdf --modo ia-primeiro --sem-env --saida /dados/resultado --logs /dados/logs
if ($LASTEXITCODE -ne 0) { throw "LLM nao homologado; consulte logs em $dir" }
$audit = Get-Content (Join-Path $dir 'resultado/auditoria.json') -Raw -Encoding UTF8 | ConvertFrom-Json
if ($audit.metodo_selecionado -ne 'ia' -or $audit.total_linhas -ne 2) { throw 'IA nao selecionada ou contagem divergente' }
$rows = @(Get-Content (Join-Path $dir 'resultado/registros.json') -Raw -Encoding UTF8 | ConvertFrom-Json)
if (@($rows | Where-Object { $_.codigo -eq 'A-1' -and $_.preco -eq '125.00' }).Count -ne 1 -or
    @($rows | Where-Object { $_.codigo -eq 'A-2' -and $_.preco -eq '350.00' }).Count -ne 1) { throw 'Precos diferentes do gabarito sintetico' }
Write-Host "SMOKE TEST LLM APROVADO: $dir"
