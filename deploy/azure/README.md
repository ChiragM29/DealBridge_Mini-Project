# DealBridge on Azure (Azure for Students)

The website runs on Azure Container Apps from the same server image as on a laptop (`deploy/huggingface/Dockerfile`).
Azure for Students needs no card and gives 100 US dollars of credit for 12 months; this set-up is planned to cost nothing.

**State on 21 December 2026:** the website is live on Azure Container Apps in East Asia, from image
`dealbridge-azure:20261221-2223` (the final code), uploaded with `-SkipBuild -DirectUpload`. The address is printed at
the end of the script. Checked from the laptop through the real pages (`runs/deploy_20261221/check_online.py`): 21 of 21
passed. The site woke in 66 seconds. Two companies in separate browsers went through request, accept, confirm and a
deal, accepted in 5 rounds in 24 seconds with no AI key. Quotations were read (OCR) and a contract was checked. The PDF
and the models answered. The private files are not served, plain http moves to https, and the login page fits a phone.
The Groq key is not set yet.

## Once, before the first upload

1. The account owner activates Azure for Students with their college email (azure.microsoft.com/free/students).
2. On this laptop, the owner signs in. A code appears; they type it at microsoft.com/devicelogin on their phone:

   ```powershell
   az login --use-device-code
   ```

   If az then says "No subscriptions found", the student offer is not active on that sign-in yet, or it sits in another
   directory of the same account: in the Azure portal, open Settings, Directories + subscriptions, find the directory
   that lists "Azure for Students", and sign in to it by its Directory ID:

   ```powershell
   az login --use-device-code --tenant <Directory ID>
   ```
3. Start Docker Desktop and wait until it says it is running.

## Upload and start

```powershell
powershell -ExecutionPolicy Bypass -File deploy\azure\deploy_azure.ps1
```

The script:

- checks the sign-in and picks a region the subscription allows (Central India when it can);
- builds the image (about 10 minutes the first time) and copies this image's logins to `runs\azure_logins.txt`;
- makes the resource group `dealbridge-rg`, a container registry (Standard tier, free for 12 months on Azure for Students),
  a Container Apps environment with no paid log storage, and the app;
- uploads the image (2 to 3 GB the first time) and prints the address, `https://dealbridge.<letters>.<region>.azurecontainerapps.io`.

Running it again later uploads a new image and moves the website to it. `-CheckOnly` checks the sign-in and region and
makes nothing. `-BuildOnly` builds the image on the laptop and stops. `-SkipBuild` sends the image already built.

- **Region.** Azure for Students allows only a few regions (on 21 December 2026: Korea Central, India South Central,
  Austria East, East Asia, Japan East). India South Central has no Container Apps, so the script picks East Asia.
- **Slow connection: add `-DirectUpload`.** Docker's own upload goes through Docker's virtual machine; on the team's
  Wi-Fi it managed 0.09 MB/s and timed out. With `-DirectUpload` the image is exported (about 600 MB, compressed) and
  `push_image.py` sends it from Windows in 8 MB pieces, each on a new connection with a time limit, at about 0.5 MB/s.
  Parts already sent are kept, so after a break the same command carries on.
- **Environment mode.** The Azure CLI now makes a new environment in "Express" mode unless told otherwise, and there the
  app may not read the registry with its own identity. The script asks for a standard environment
  (`--environment-mode WorkloadProfiles`, free Consumption plan), so no registry password is stored anywhere.
- Azure for Students does not allow building in the cloud (`az acr build` answers "TasksOperationsNotAllowed"), so the
  image is always built on the laptop.

## The Groq key

The owner types the key here; it is not shown, and it is kept by Azure as a secret of the app:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\azure\set_groq_key.ps1
```

Without a key, the AIs still negotiate inside the rules, in plain sentences.

## What to tell the testers

- **Logins.** Each build makes new random passwords for all 22 logins. They are in `runs\azure_logins.txt`. Send each
  tester only their own company's login, privately, never in a group chat or on GitHub.
- **Waking up.** The app sleeps while nobody visits (then it costs nothing). The first visit after a quiet spell takes a
  minute or two.
- **Data is reset.** Every restart starts again from the image's clean data, so deals made online are not kept. After a
  restart, everyone logs in again.
- **AI limit.** Groq's free plan allows 100 requests a day for each model. A five-round deal uses about 25, so one model
  covers about 4 deals a day. The server uses three models in turn (gpt-oss-120b, then gpt-oss-20b, then qwen3.8-27b),
  which gives about 12 deals a day. After that, the AIs go on in plain sentences until the next day.

## Size and cost

| Item | Setting | Cost |
|---|---|---|
| App | 1 vCPU, 2 GB memory (the site peaks near 1 GB while reading quotations), at most 1 copy, 0 when idle | about 50 awake hours a month fit in the free monthly allowance |
| Registry | Standard, about 2.3 GB stored | free for the first 12 months |
| Logs | none kept | nothing |

If the app is kept always on (minimum 1 copy), it costs about 22 US dollars a month from the credit.

## Removing everything

Deleting the resource group removes the app, the registry and the uploaded images. Ask the team first, because the address
stops working.

```powershell
az group delete -n dealbridge-rg
```
