# Deploying RoofIQ to Azure Container Apps

Step-by-step guide for running this Django app (the existing `Dockerfile`) on **Azure Container Apps**,
with the image in **Azure Container Registry (ACR)** and data in **Azure Database for PostgreSQL**.

All commands are for **PowerShell** on Windows. You do **not** need Docker installed locally – the image is
built by **GitHub Actions** (`.github/workflows/azure-build.yml`) and pushed to ACR. (`az acr build` is not
used because ACR Tasks are blocked on *Azure for Students* / free subscriptions.)

```
 git push ──► GitHub Actions (docker build) ──► Azure Container Registry ──image──► Container App (:8080)
                                                                     │
                                                                     ▼
                                                    Azure Database for PostgreSQL
```

---

## 0. What the app needs (already prepared in this repo)

| Item | Where | Note |
|---|---|---|
| Port | `Dockerfile`, `gunicorn.conf.py` | listens on `8080` → set ingress target port to 8080 |
| Migrations | `gunicorn.conf.py` | run automatically at start-up |
| Static files | WhiteNoise, collected at build time | nothing extra to configure |
| Secret key | `DJANGO_SECRET_KEY` | **must** be set, otherwise logins break after every restart |
| Allowed hosts | `DJANGO_ALLOWED_HOSTS` | the Dockerfile default is `.run.app` (Google) – **override** with `.azurecontainerapps.io` |
| Database | `DATABASE_ENGINE=postgresql` + `DATABASE_*` | SQLite inside a container is lost on every restart/redeploy |
| Memory | ~250 MB per worker (numpy/scipy/rasterio) | use at least 1 vCPU / 2 GiB |

---

## 1. Prerequisites

1. An Azure subscription (https://portal.azure.com).
2. Azure CLI – install, then reopen PowerShell:

```powershell
winget install -e --id Microsoft.AzureCLI
```

3. Sign in and add the Container Apps extension:

```powershell
az login
```

```powershell
az extension add --name containerapp --upgrade
```

```powershell
az provider register --namespace Microsoft.App
```

```powershell
az provider register --namespace Microsoft.OperationalInsights
```

```powershell
az provider register --namespace Microsoft.ContainerRegistry
```

```powershell
az provider register --namespace Microsoft.DBforPostgreSQL
```

Registration takes 1–5 minutes. Check that all four show `Registered` before step 4:

```powershell
foreach ($ns in "Microsoft.App","Microsoft.OperationalInsights","Microsoft.ContainerRegistry","Microsoft.DBforPostgreSQL") { "$ns : $(az provider show --namespace $ns --query registrationState -o tsv)" }
```

If you have more than one subscription, pick one: `az account set --subscription "<name or id>"`.

---

## 2. Set variables

Open PowerShell **in this folder** (`E:\C-project\RoofIQ-deploy`) and keep the same window open for all
following steps. Names of the registry and the database server must be globally unique, lowercase, no dashes
for the registry.

```powershell
$RG       = "roofiq-rg"
$LOCATION = "francecentral"              # must be a region your subscription allows (see below)
$ACR      = "roofiqacr$(Get-Random -Maximum 99999)"
$ENVNAME  = "roofiq-env"
$APP      = "roofiq"
$PG       = "roofiq-pg-$(Get-Random -Maximum 99999)"
$PGUSER   = "roofiqadmin"
$PGPASS   = "Rf!" + [guid]::NewGuid().ToString("N")          # strong random password
$DJANGO_KEY = python -c "import secrets; print(secrets.token_urlsafe(64))"
```

> **Region restriction:** free / student / trial subscriptions often allow only a few regions
> (error `RequestDisallowedByAzure`). List the allowed ones and pick one of them for `$LOCATION`:
>
> `az policy assignment list --query "[].parameters.listOfAllowedLocations.value" -o tsv`

> Write down `$ACR`, `$PG` and `$PGPASS` (e.g. `echo $PGPASS`) – you will need them if you open a new window.
> Store them in a password manager, not in git.

---

## 3. Create the resource group

```powershell
az group create --name $RG --location $LOCATION
```

---

## 4. Create the container registry and build the image

```powershell
az acr create --resource-group $RG --name $ACR --sku Basic
```

### 4a. Give GitHub access to the registry

Turn on the registry's admin login and print the three values GitHub needs:

```powershell
az acr update --name $ACR --admin-enabled true
```

```powershell
"ACR_LOGIN_SERVER = $ACR.azurecr.io"; "ACR_USERNAME     = $(az acr credential show --name $ACR --query username -o tsv)"; "ACR_PASSWORD     = $(az acr credential show --name $ACR --query 'passwords[0].value' -o tsv)"
```

On GitHub open the repository → **Settings → Secrets and variables → Actions → New repository secret** and
create three secrets with exactly these names: `ACR_LOGIN_SERVER`, `ACR_USERNAME`, `ACR_PASSWORD`.

### 4b. Build the image

Commit and push `.github/workflows/azure-build.yml` to `main` (every later push to `main` builds a new
image too). You can also start it by hand: GitHub → **Actions → Build image for Azure → Run workflow**.

The first build takes ~5–10 minutes. The log shows `native libs OK` and the Django `check` – if the build
fails, the error is in the log. Then verify the image is in the registry:

```powershell
az acr repository show-tags --name $ACR --repository roofiq -o table
```

You should see `latest` and a long commit hash.

---

## 5. Create the PostgreSQL database

```powershell
az postgres flexible-server create `
  --resource-group $RG --name $PG --location $LOCATION `
  --admin-user $PGUSER --admin-password $PGPASS `
  --tier Burstable --sku-name Standard_B1ms --storage-size 32 --version 16 `
  --public-access 0.0.0.0 --yes
```

`--public-access 0.0.0.0` allows connections from Azure services (including Container Apps) only.

```powershell
az postgres flexible-server db create --resource-group $RG --server-name $PG --name roofiq
```

> Just want to try it quickly? You can skip this step and leave out all `DATABASE_*` variables in step 7 –
> the app will use SQLite, but **all users and analyses disappear on every restart or redeploy**.

---

## 6. Create the Container Apps environment

This also creates a Log Analytics workspace for logs.

```powershell
az containerapp env create --name $ENVNAME --resource-group $RG --location $LOCATION
```

---

## 7. Create the container app

Read the registry password into a variable first (admin login was enabled in step 4a):

```powershell
$ACRPASS = az acr credential show --name $ACR --query "passwords[0].value" -o tsv
```

```powershell
az containerapp create `
  --name $APP --resource-group $RG --environment $ENVNAME `
  --image "$ACR.azurecr.io/roofiq:latest" `
  --registry-server "$ACR.azurecr.io" --registry-username $ACR --registry-password $ACRPASS `
  --target-port 8080 --ingress external `
  --cpu 1.0 --memory 2.0Gi `
  --min-replicas 1 --max-replicas 3 `
  --secrets "django-secret-key=$DJANGO_KEY" "db-password=$PGPASS" `
  --env-vars `
    "DJANGO_SECRET_KEY=secretref:django-secret-key" `
    "DJANGO_DEBUG=0" `
    "DJANGO_ALLOWED_HOSTS=.azurecontainerapps.io,localhost,127.0.0.1" `
    "DATABASE_ENGINE=postgresql" `
    "DATABASE_HOST=$PG.postgres.database.azure.com" `
    "DATABASE_PORT=5432" `
    "DATABASE_NAME=roofiq" `
    "DATABASE_USER=$PGUSER" `
    "DATABASE_PASSWORD=secretref:db-password" `
    "GEOCODER_USER_AGENT=RoofIQ/1.0 (contact: your-email@example.com)" `
    "PVGIS_ENABLED=1" `
    "ROOFIQ_OFFLINE=0"
```

Notes:

* The registry password is stored as a secret of the container app, so it is not visible in its settings.
* `--min-replicas 1` keeps one instance warm (the app loads heavy libraries, cold starts take ~10–20 s).
  Use `0` to pay nothing while idle.
* Replace the e-mail in `GEOCODER_USER_AGENT` – Nominatim requires a real contact.
* **AI assistant (optional):** add a secret and variables, e.g.

```powershell
az containerapp secret set --name $APP --resource-group $RG --secrets "anthropic-key=<your-key>"
```

```powershell
az containerapp update --name $APP --resource-group $RG --set-env-vars "AI_PROVIDER=anthropic" "AI_MODEL=claude-opus-5-5" "ANTHROPIC_API_KEY=secretref:anthropic-key"
```

---

## 8. Open the app

```powershell
az containerapp show --name $APP --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv
```

Open `https://<that-address>/` in the browser.

Check the logs (you should see `migrate: ...` lines and `RoofIQ: migrations OK`):

```powershell
az containerapp logs show --name $APP --resource-group $RG --follow
```

---

## 9. Create an admin user

```powershell
az containerapp exec --name $APP --resource-group $RG --command "python manage.py createsuperuser"
```

Then log in at `https://<address>/admin/`.

---

## 10. Deploy a new version

Push your changes to `main` on GitHub and wait for the **Build image for Azure** workflow to finish. Then
point the app at the new image, tagged with the commit hash (a unique tag makes Azure create a new revision):

```powershell
$TAG = git rev-parse HEAD
```

```powershell
az containerapp update --name $APP --resource-group $RG --image "$ACR.azurecr.io/roofiq:$TAG"
```

Migrations run automatically when the new revision starts.

---

## 11. Custom domain (optional, e.g. a domain from WEDOS)

Container Apps does not give the app its own IP address. Use a **CNAME** for `www`, and an **A** record to
the environment's IP only for the bare domain (`example.cz`). Azure also needs a **TXT** record `asuid`
to prove you own the domain. HTTPS certificates are free (managed by Azure).

### 11a. Get the values from Azure

```powershell
$DOMAIN = "example.cz"     # your domain, without www
```

```powershell
"FQDN      = $(az containerapp show --name $APP --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv)"; "IP        = $(az containerapp env show --name $ENVNAME --resource-group $RG --query properties.staticIp -o tsv)"; "VERIFY_ID = $(az containerapp show --name $APP --resource-group $RG --query properties.customDomainVerificationId -o tsv)"
```

### 11b. Add DNS records at WEDOS

client.wedos.com → **Domény** (Domains) → your domain → **DNS záznamy** (DNS records). The domain must use
WEDOS name servers (default for domains bought there). Delete existing `A` / `AAAA` records for the bare
domain and `www` (WEDOS parking), then add:

| Name (Název) | Type | Data (Hodnota) |
|---|---|---|
| `www` | CNAME | FQDN from 11a, e.g. `roofiq.xxxx.belgiumcentral.azurecontainerapps.io` |
| `asuid.www` | TXT | VERIFY_ID |
| *(empty – bare domain)* | A | IP from 11a |
| `asuid` | TXT | VERIFY_ID |

Save and **apply / confirm the changes** (WEDOS applies DNS changes only after confirmation). It usually
takes 5–30 minutes. Check:

```powershell
Resolve-DnsName "www.$DOMAIN" -Type CNAME; Resolve-DnsName $DOMAIN -Type A; Resolve-DnsName "asuid.$DOMAIN" -Type TXT
```

### 11c. Bind the domains in Azure (with free certificates)

```powershell
az containerapp hostname add --hostname "www.$DOMAIN" --name $APP --resource-group $RG
```

```powershell
az containerapp hostname bind --hostname "www.$DOMAIN" --name $APP --resource-group $RG --environment $ENVNAME --validation-method CNAME
```

```powershell
az containerapp hostname add --hostname $DOMAIN --name $APP --resource-group $RG
```

```powershell
az containerapp hostname bind --hostname $DOMAIN --name $APP --resource-group $RG --environment $ENVNAME --validation-method HTTP
```

Issuing each certificate takes a few minutes.

### 11d. Allow the domain in Django

```powershell
az containerapp update --name $APP --resource-group $RG --set-env-vars "DJANGO_ALLOWED_HOSTS=.azurecontainerapps.io,$DOMAIN,www.$DOMAIN" "DJANGO_CSRF_TRUSTED_ORIGINS=https://$DOMAIN,https://www.$DOMAIN"
```

Open `https://www.<your domain>/`.

---

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Bad Request (400)` | host not in `DJANGO_ALLOWED_HOSTS` – check step 7 / 11 |
| `CSRF verification failed` on login/forms | custom domain missing in `DJANGO_CSRF_TRUSTED_ORIGINS` |
| Logged out after a while / login does not stick | `DJANGO_SECRET_KEY` not set (log shows `WARNING: DJANGO_SECRET_KEY is not set`) |
| `MIGRATIONS FAILED` in log, DB pages error | wrong `DATABASE_*` values, or firewall: re-run step 5 with `--public-access 0.0.0.0` / `az postgres flexible-server firewall-rule create ... --start-ip-address 0.0.0.0 --end-ip-address 0.0.0.0` |
| `SkuNotAvailable` when creating PostgreSQL | that size has no free capacity for your subscription in the region – set `$LOCATION` to another allowed region (e.g. `swedencentral`) for steps 5–7, or use `--sku-name Standard_B2s` |
| Container restarts, `OOMKilled` | raise memory (`az containerapp update --cpu 2.0 --memory 4.0Gi`) or keep `WEB_CONCURRENCY=1` |
| Image pull fails / `MANIFEST_UNKNOWN` | the GitHub workflow has not finished (or failed) – check GitHub → Actions, and `az acr repository show-tags --name $ACR --repository roofiq` |
| GitHub Actions: `unauthorized` at login | wrong `ACR_*` secret names or values (step 4a) |
| Analysis is slow / times out | external ČÚZK/PVGIS calls; `GUNICORN_TIMEOUT` (default 120 s) can be raised via env var |

List revisions and their health:

```powershell
az containerapp revision list --name $APP --resource-group $RG -o table
```

---

## Costs and clean-up

Rough monthly costs (West Europe, 2026 list prices may differ): Container App 1 vCPU/2 GiB always on
~€40–60 (much less with `--min-replicas 0`), PostgreSQL B1ms ~€15, ACR Basic ~€5.

Delete **everything** created by this guide (cannot be undone – the database is deleted too):

```powershell
az group delete --name $RG --yes --no-wait
```
