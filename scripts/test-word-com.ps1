param(
    [string]$Python = "python",
    [int]$TimeoutSeconds = 180
)

$ErrorActionPreference = "Stop"
$repositoryRoot = Split-Path -Parent $PSScriptRoot
$resolvedRoot = (Resolve-Path -LiteralPath $repositoryRoot).Path
if (-not (Test-Path -LiteralPath (Join-Path $resolvedRoot "pyproject.toml"))) {
    throw "Repository root could not be verified."
}

$env:WORDFORMATTER_RUN_WORD_COM_TESTS = "1"
Push-Location $resolvedRoot
try {
    & $Python -m pytest tests/integration/test_word_com_finalizer.py -m windows_word -q
    if ($LASTEXITCODE -ne 0) {
        throw "Word COM smoke test failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
    Remove-Item Env:WORDFORMATTER_RUN_WORD_COM_TESTS -ErrorAction SilentlyContinue
}
