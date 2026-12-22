<#
Give the DealBridge app on Azure its Groq key, or a new one after the old key is changed.

    powershell -ExecutionPolicy Bypass -File deploy\azure\set_groq_key.ps1

The key is typed here (nothing is shown), kept by Azure as a secret of the app and handed to the server as GROQ_API_KEY.
It is never written in a file or shown in the output.
#>
param(
    [string]$ResourceGroup = "dealbridge-rg",
    [string]$App = "dealbridge"
)

$az = 'C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd'
if (-not (Test-Path $az)) { $az = "az" }

& $az containerapp show -n $App -g $ResourceGroup --query name -o tsv --only-show-errors 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "No app $App in ${ResourceGroup}. Sign in (az login --tenant <Directory ID>) and run deploy_azure.ps1 first." -ForegroundColor Red; exit 1 }

$secure = Read-Host "Paste the Groq API key (it is not shown)" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $key = ([Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)).Trim()
    if ($key -notmatch '^gsk_[A-Za-z0-9]{20,}$') { Write-Host "That does not look like a Groq key (they start with gsk_). Nothing was changed." -ForegroundColor Red; exit 1 }
    & $az containerapp secret set -n $App -g $ResourceGroup --secrets "groq-api-key=$key" -o none --only-show-errors
    if ($LASTEXITCODE -ne 0) { Write-Host "Azure did not take the key (the message above says why)." -ForegroundColor Red; exit 1 }
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    $key = $null
}

# a new revision of the app reads the secret; the date makes sure one is made even when only the key's value changed
& $az containerapp update -n $App -g $ResourceGroup --set-env-vars "GROQ_API_KEY=secretref:groq-api-key" "GROQ_KEY_SET=$(Get-Date -Format s)" -o none --only-show-errors
if ($LASTEXITCODE -ne 0) { Write-Host "The key is stored, but the app was not restarted with it (the message above says why)." -ForegroundColor Red; exit 1 }
Write-Host "Done: the app restarts with the key (about a minute)." -ForegroundColor Green
