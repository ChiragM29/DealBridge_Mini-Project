<#
Put the DealBridge website on Azure Container Apps (Azure for Students), or bring an earlier upload up to date.

    powershell -ExecutionPolicy Bypass -File deploy\azure\deploy_azure.ps1               build, upload, start; prints the address
    powershell -ExecutionPolicy Bypass -File deploy\azure\deploy_azure.ps1 -BuildOnly    only build the server image on this laptop
    powershell -ExecutionPolicy Bypass -File deploy\azure\deploy_azure.ps1 -CheckOnly    only check the sign-in and the region
    add -DirectUpload on a slow connection: Windows sends the image itself, in resumable pieces (push_image.py)
    add -SkipBuild to send the image already built on this laptop (dealbridge-azure:latest)

Before the first run: the subscription's owner signs in once with   az login --tenant <Directory ID>   (a Windows sign-in window;
the phone-code sign-in, --use-device-code, was refused by the directory's security defaults on 22 Dec 2026), and Docker Desktop is running. Running the script again later uploads a new image and switches the website to it.
The Groq key is given separately with set_groq_key.ps1 (it is typed there, never written in a file).

What it makes, in one resource group: a container registry (Standard: free for 12 months on Azure for Students), a Container Apps
environment with no paid log storage, and the app: 1 vCPU, 2 GB of memory, port 7860, open to the internet over HTTPS, at most one
copy (logins are kept in the server's memory) and none while nobody visits (then it costs nothing, and the first visit takes a
minute or two to wake it).
#>
param(
    [string]$Location = "centralindia",
    [string]$ResourceGroup = "dealbridge-rg",
    [string]$App = "dealbridge",
    [string]$Environment = "dealbridge-env",  # Azure for Students allows only one environment per subscription
    [string]$Registry = "",  # empty: "dealbridge" and the first 8 characters of the subscription id (registry names are worldwide)
    [switch]$BuildOnly,
    [switch]$SkipBuild,
    [switch]$DirectUpload,  # send the image from Windows instead of through Docker (for a slow connection; uses push_image.py)
    [switch]$CheckOnly
)

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$python = Join-Path $root ".venv\Scripts\python.exe"
$buildFolder = Join-Path $root "runs\azure_build"
$logins = Join-Path $root "runs\azure_logins.txt"
$image = "dealbridge-azure"

function Write-Step([string]$text) { Write-Host ""; Write-Host "== $text" -ForegroundColor Cyan }
function Stop-Here([string]$text) { Write-Host $text -ForegroundColor Red; exit 1 }
function Test-Ok([string]$what) { if ($LASTEXITCODE -ne 0) { Stop-Here "Stopped: $what did not work (the message above says why)." } }

$az = 'C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd'
if (-not (Test-Path $az)) {
    $found = Get-Command az -ErrorAction SilentlyContinue
    if ($found) { $az = $found.Source } elseif (-not $BuildOnly) { Stop-Here "The Azure CLI is not installed: https://aka.ms/installazurecliwindows" }
}

# ------------------------------------------------------------------ 1. who is signed in, and where may they build
if (-not $BuildOnly) {
    Write-Step "Checking the Azure sign-in"
    $account = & $az account show -o json --only-show-errors 2>$null
    if ($LASTEXITCODE -ne 0 -or -not $account) {
        Stop-Here "Nobody is signed in to Azure on this laptop. The subscription's owner runs:  az login --tenant <Directory ID>  then this script again."
    }
    $account = ($account -join "`n") | ConvertFrom-Json
    Write-Host "Subscription: $($account.name) ($($account.state))"
    if ($account.state -ne "Enabled") { Stop-Here "The subscription is not active, so nothing can be made in it." }
    if (-not $Registry) { $Registry = "dealbridge" + ($account.id -replace "-", "").Substring(0, 8).ToLower() }

    # Azure for Students allows only a few regions; the allowed list is a policy on the subscription
    $raw = & $az policy assignment list --query "[].parameters.listOfAllowedLocations.value" -o json --only-show-errors 2>$null
    $allowed = @()
    if ($LASTEXITCODE -eq 0 -and $raw) {
        foreach ($list in (($raw -join "`n") | ConvertFrom-Json)) { if ($list) { $allowed += $list } }
    }
    $allowed = @($allowed | ForEach-Object { "$_".ToLower() } | Select-Object -Unique)
    if ($allowed.Count -gt 0) {
        Write-Host "Regions this subscription may use: $($allowed -join ', ')"
        if ($allowed -notcontains $Location) {
            # not eastasia: Groq refuses requests from Hong Kong (HTTP 403, PermissionDeniedError; found on 22 Dec 2026), so the
            # agents there could only write plain sentences. India South Central has no Container Apps.
            $pick = @("centralindia", "southindia", "westindia", "southeastasia", "japaneast", "koreacentral") | Where-Object { $allowed -contains $_ } | Select-Object -First 1
            if (-not $pick) { $pick = $allowed[0] }
            Write-Host "$Location is not allowed here, so $pick is used instead."
            $Location = $pick
        }
    }
    Write-Host "Region: $Location   resource group: $ResourceGroup   registry: $Registry   app: $App"
    if ($CheckOnly) { Write-Host "Check only: nothing was made."; exit 0 }
}

# ------------------------------------------------------------------ 2. the server image
& docker info --format "{{.ServerVersion}}" 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Stop-Here "Docker is not running: start Docker Desktop, wait until it says it is running, then run this again." }
$tag = Get-Date -Format "yyyyMMdd-HHmm"
if ($SkipBuild) {
    $tag = "latest"
    & docker image inspect "${image}:latest" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { Stop-Here "There is no image ${image}:latest on this laptop yet: run without -SkipBuild." }
} else {
    Write-Step "Writing the server's files into runs\azure_build"
    & $python (Join-Path $root "deploy_hf.py") --folder $buildFolder
    Test-Ok "writing the files"
    Write-Step "Building the image (about 10 minutes the first time, less later)"
    & docker build -t "${image}:$tag" -t "${image}:latest" $buildFolder
    Test-Ok "building the image"
    # The image makes its own database with new random passwords; keep a copy for the people who will test (never share it openly)
    $box = (& docker create "${image}:$tag").Trim()
    & docker cp "${box}:/home/user/app/demo_users.txt" $logins | Out-Null
    $copied = $LASTEXITCODE
    & docker rm $box | Out-Null
    if ($copied -ne 0) { Stop-Here "Could not copy the logins out of the image." }
    Write-Host "This image's logins are in runs\azure_logins.txt (a new build makes new passwords)."
}
if ($BuildOnly) { Write-Host "Built ${image}:$tag. Try it here with:  docker run --rm -p 7860:7860 ${image}:$tag"; exit 0 }

# ------------------------------------------------------------------ 3. the registry, the upload, the app
Write-Step "Making sure the services are switched on (once per subscription)"
foreach ($ns in @("Microsoft.ContainerRegistry", "Microsoft.App", "Microsoft.OperationalInsights")) {
    & $az provider register --namespace $ns --wait --only-show-errors
    Test-Ok "switching on $ns"
}

Write-Step "Resource group $ResourceGroup"
# an existing group is kept wherever it is (a group is only a folder; making it again in another region fails)
if ("$(& $az group exists -n $ResourceGroup --only-show-errors)".Trim() -ne "true") {
    & $az group create -n $ResourceGroup -l $Location -o none --only-show-errors
    Test-Ok "making the resource group"
}

Write-Step "Container registry $Registry"
$server = & $az acr show -n $Registry -g $ResourceGroup --query loginServer -o tsv --only-show-errors 2>$null
if ($LASTEXITCODE -ne 0 -or -not $server) {
    $free = & $az acr check-name -n $Registry --query nameAvailable -o tsv --only-show-errors
    if ("$free".Trim() -ne "true") { Stop-Here "The registry name $Registry is taken; run again with -Registry <another name, letters and digits only>." }
    & $az acr create -n $Registry -g $ResourceGroup -l $Location --sku Standard -o none --only-show-errors
    Test-Ok "making the registry"
    $server = & $az acr show -n $Registry -g $ResourceGroup --query loginServer -o tsv --only-show-errors
}
$server = "$server".Trim()

if ($DirectUpload) {
    # Docker's own upload goes through its virtual machine; on a slow Wi-Fi it crawled and timed out (21 Dec 2026), so the
    # image is exported (about 600 MB, already compressed) and Windows sends it in resumable pieces. Parts already in the
    # registry are skipped, so after a break the same command carries on.
    Write-Step "Uploading the image to $server straight from Windows (about 600 MB the first time)"
    $tar = Join-Path $root "runs\azure_image.tar"
    & docker save "${image}:$tag" -o $tar
    Test-Ok "exporting the image"
    & $python -u (Join-Path $PSScriptRoot "push_image.py") $tar $Registry dealbridge $tag
    $sent = $LASTEXITCODE
    Remove-Item $tar -ErrorAction SilentlyContinue
    if ($sent -ne 0) { Stop-Here "Stopped: uploading the image did not work (the message above says why)." }
} else {
    Write-Step "Uploading the image to $server (2 to 3 GB the first time; later uploads send only what changed)"
    & $az acr login -n $Registry --only-show-errors
    Test-Ok "signing Docker in to the registry"
    & docker tag "${image}:$tag" "$server/dealbridge:$tag"
    & docker push "$server/dealbridge:$tag"
    Test-Ok "uploading the image"
}

Write-Step "Container Apps environment $Environment"
$mode = & $az containerapp env show -n $Environment -g $ResourceGroup --query properties.environmentMode -o tsv --only-show-errors 2>$null
if ($LASTEXITCODE -ne 0) {
    # a standard environment (workload profiles, the free Consumption plan): the CLI's default in December 2026 is the new
    # "Express" mode, where the app may not read the registry with its own identity (ExpressRegistrySystemIdentityNotSupported)
    & $az containerapp env create -n $Environment -g $ResourceGroup -l $Location --environment-mode WorkloadProfiles `
        --logs-destination none -o none --only-show-errors
    Test-Ok "making the environment"
} elseif ("$mode".Trim() -eq "Express") {
    Stop-Here "The environment $Environment is in Express mode, where the app cannot read the registry with its own identity. Delete it (az containerapp env delete -n $Environment -g $ResourceGroup) and run this again."
}

Write-Step "The app $App"
& $az containerapp show -n $App -g $ResourceGroup --query name -o tsv --only-show-errors 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    # the app's own identity reads the registry, so no registry password is stored anywhere
    & $az containerapp create -n $App -g $ResourceGroup --environment $Environment --image "$server/dealbridge:$tag" `
        --registry-server $server --registry-identity system --ingress external --target-port 7860 `
        --cpu 1.0 --memory 2.0Gi --min-replicas 0 --max-replicas 1 -o none --only-show-errors
    Test-Ok "making the app"
} else {
    & $az containerapp update -n $App -g $ResourceGroup --image "$server/dealbridge:$tag" -o none --only-show-errors
    Test-Ok "switching the app to the new image"
}

$fqdn = (& $az containerapp show -n $App -g $ResourceGroup --query properties.configuration.ingress.fqdn -o tsv --only-show-errors).Trim()
Write-Host ""
Write-Host "DealBridge is at  https://$fqdn" -ForegroundColor Green
Write-Host "The first visit wakes it (a minute or two). Give it the Groq key once with deploy\azure\set_groq_key.ps1;"
Write-Host "without a key the AIs still negotiate inside the rules, in plain sentences."
