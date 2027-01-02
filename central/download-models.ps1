param(
    [string]$ModelDirectory = 'C:\models',
    [ValidateSet('tiny', 'base', 'small')]
    [string]$WhisperModel = 'tiny'
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$whisperSources = @{
    tiny = @{
        Directory = 'whisper'
        Url = 'https://huggingface.co/Systran/faster-whisper-tiny/resolve/d90ca5fe260221311c53c58e660288d3deb8d356'
    }
    base = @{
        Directory = 'whisper-base'
        Url = 'https://huggingface.co/Systran/faster-whisper-base/resolve/ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66'
    }
    small = @{
        Directory = 'whisper-small'
        Url = 'https://huggingface.co/Systran/faster-whisper-small/resolve/536b0662742c02347bc0e980a01041f333bce120'
    }
}

$whisperConfig = $whisperSources[$WhisperModel]
$whisperDirectory = Join-Path $ModelDirectory $whisperConfig.Directory
New-Item -ItemType Directory -Force -Path $whisperDirectory | Out-Null

$whisperUrl = $whisperConfig.Url
$piperUrl = 'https://huggingface.co/rhasspy/piper-voices/resolve/5ec43b186ef915a195d3ddbcfd9916e76c503c3f/ca/ca_ES/upc_ona/medium'
$downloads = @(
    @{ Url = "$whisperUrl/model.bin"; Destination = (Join-Path $whisperDirectory 'model.bin') }
    @{ Url = "$whisperUrl/config.json"; Destination = (Join-Path $whisperDirectory 'config.json') }
    @{ Url = "$whisperUrl/tokenizer.json"; Destination = (Join-Path $whisperDirectory 'tokenizer.json') }
    @{ Url = "$whisperUrl/vocabulary.txt"; Destination = (Join-Path $whisperDirectory 'vocabulary.txt') }
    @{ Url = "$piperUrl/ca_ES-upc_ona-medium.onnx"; Destination = (Join-Path $ModelDirectory 'ca_ES-upc_ona-medium.onnx') }
    @{ Url = "$piperUrl/ca_ES-upc_ona-medium.onnx.json"; Destination = (Join-Path $ModelDirectory 'ca_ES-upc_ona-medium.onnx.json') }
)

foreach ($download in $downloads) {
    if (Test-Path -LiteralPath $download.Destination) {
        if (-not (Test-Path -LiteralPath $download.Destination -PathType Leaf)) {
            throw "La destinacio no es un fitxer: $($download.Destination)"
        }
        Write-Warning "El fitxer ja existeix; no es comprovara ni se sobreescriura: $($download.Destination)"
        continue
    }

    $temporaryFile = "$($download.Destination).$([guid]::NewGuid().ToString('N')).tmp"
    try {
        Write-Host "Descarregant $($download.Destination)..."
        Invoke-WebRequest -Uri $download.Url -OutFile $temporaryFile -UseBasicParsing
        Move-Item -LiteralPath $temporaryFile -Destination $download.Destination
    }
    finally {
        if (Test-Path -LiteralPath $temporaryFile) {
            Remove-Item -LiteralPath $temporaryFile
        }
    }
}

$env:MINA_STT_MODEL_DIR = $whisperDirectory
$env:MINA_PIPER_MODEL = Join-Path $ModelDirectory 'ca_ES-upc_ona-medium.onnx'
Write-Host "Models descarregats ($WhisperModel) i variables configurades per a aquesta sessio."
