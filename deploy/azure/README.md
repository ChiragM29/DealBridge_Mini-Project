# DealBridge on Azure (Azure for Students)

The website runs on Azure Container Apps from the same server image as on a laptop (`deploy/huggingface/Dockerfile`).
Azure for Students needs no card and gives 100 US dollars of credit for 12 months; this set-up is planned to cost nothing.

**State on 23 December 2026:** the website is live on Azure Container Apps in Japan East, at
https://dealbridge.purpleground-6fa3112e.japaneast.azurecontainerapps.io, from image `dealbridge-azure:20261221-2223`
(the final code), with the Groq key as a hidden secret. Checked from the laptop through the real pages
(`runs/deploy_20261221/check_online.py`): 21 of 21 passed. Two companies in separate browsers went through request,
accept, confirm and a deal, accepted in 5 rounds in 101 seconds; the eight offer messages were written by the Groq
models (15 calls to gpt-oss-120b, none in plain sentences). Quotations were read (OCR), a contract was checked, the PDF
and the models answered, the private files are not served, plain http moves to https, and the login page fits a phone.

It first ran in East Asia (21 December: 21 of 21, with no key). When the key was added on 22 December, every model call
from there was refused (Groq does not serve Hong Kong), so on 23 December the app and its environment were made again
in Japan East from the same image (`runs/deploy_20261223/move_to_japan.ps1` and `move_to_japan_2.ps1`).

## Once, before the first upload

1. The account owner activates Azure for Students with their college email (azure.microsoft.com/free/students).
2. On this laptop, the owner signs in. The subscription sits in a second directory of the owner's account: in the Azure
   portal, open Settings, Directories + subscriptions, find the directory that lists "Azure for Students", and sign in
   to it by its Directory ID. A Windows sign-in window opens (untick "Allow my organization to manage my device"):

   ```powershell
   az login --tenant <Directory ID>
   ```

   The phone-code sign-in (`az login --use-device-code`) worked on 21 December 2026, but on 22 December the directory's
   security defaults refused it ("AADSTS530035: Access has been blocked by security defaults", then "You don't have
   access to this"); the sign-in window above worked. If az says "No subscriptions found", the student offer is not
   active on that sign-in yet, or the wrong directory was named.
3. Start Docker Desktop and wait until it says it is running.

## Upload and start

```powershell
powershell -ExecutionPolicy Bypass -File deploy\azure\deploy_azure.ps1
```

The script:

- checks the sign-in and picks a region the subscription allows (Central India when it can, else Japan East);
- builds the image (about 10 minutes the first time) and copies this image's logins to `runs\azure_logins.txt`;
- makes the resource group `dealbridge-rg`, a container registry (Standard tier, free for 12 months on Azure for Students),
  a Container Apps environment with no paid log storage, and the app;
- uploads the image (2 to 3 GB the first time) and prints the address, `https://dealbridge.<letters>.<region>.azurecontainerapps.io`.

Running it again later uploads a new image and moves the website to it. `-CheckOnly` checks the sign-in and region and
makes nothing. `-BuildOnly` builds the image on the laptop and stops. `-SkipBuild` sends the image already built.

- **Region.** Azure for Students allows only a few regions (on 21 December 2026: Korea Central, India South Central,
  Austria East, East Asia, Japan East). India South Central has no Container Apps. The site first ran in East Asia (Hong
  Kong), but Groq refuses requests from there: every model call failed with HTTP 403 (PermissionDeniedError), while the
  same key worked from India. So on 23 December the app was made again in Japan East (Tokyo), and the script no longer
  picks East Asia. The registry stayed in East Asia; the app pulls the image from there.
- **Only one environment.** Azure for Students allows one Container Apps environment per subscription
  (MaxNumberOfGlobalEnvironmentsInSubExceeded). To move regions, delete the app and the environment first, then wait until
  `az containerapp env list` is empty: on 23 December the old environment took over half an hour to go
  ("ScheduledForDelete"), longer than az waits.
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

Without a key, the AIs still negotiate inside the rules, in plain sentences. The key was added on 23 December. If the
site ever writes only plain sentences although a key is set, check the contract page with the model switched on: its
note names the error (PermissionDeniedError: the region is refused; AuthenticationError: the key is wrong or deleted).
A new or changed key: run the same script again.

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
