# Deploying ai.Mafia on one AWS server (Lightsail or EC2)

One small Linux server runs three containers: the app, PostgreSQL (so games survive restarts) and
Caddy (automatic HTTPS, WebSocket-friendly). Roughly $10-15/month - check current AWS pricing.

> Keep it to **one server and one app container**: game rooms live in the app's memory, so a join
> code only works on the instance that holds the room.

## 1. Create the server
**Lightsail (simplest)**
1. Lightsail -> Create instance -> Linux/Unix -> *OS only* -> **Ubuntu 24.04**.
2. Plan with **2 GB RAM or more** (the frontend build needs it).
3. Create, then **Networking -> Create static IP** and attach it to the instance.
4. Instance -> Networking -> IPv4 Firewall: allow **HTTP 80** and **HTTPS 443** (SSH 22 is already there;
   restrict it to your own IP if you can).

**EC2 alternative:** `t4g.small` (ARM) or `t3.small`, Ubuntu 24.04, an Elastic IP, and a security group
that allows 22 (your IP), 80 and 443.

## 2. Point your domain at it
Create an **A record** (Route 53 or your registrar): `play.yourdomain.com` -> the static IP.
Check with `nslookup play.yourdomain.com` before continuing; Caddy needs it to issue the certificate.

## 3. Install Docker (on the server, over SSH)
```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && newgrp docker
docker compose version
```

## 4. Get the code and configure
```bash
git clone https://github.com/sandhale/aimafia.git
cd aimafia/deploy
cp env.example .env
nano .env
```
Set at least:
- `DOMAIN` - your hostname from step 2
- `POSTGRES_PASSWORD` - a long random string, **letters and digits only**
- `LLM_API_KEY` - a **new, long-term** Bedrock API key (create it under Bedrock -> API keys; do not reuse a key
  that was ever pasted into chat or a file in the repo)

Then lock the file down: `chmod 600 .env`. It is git-ignored; never commit it.

## 5. Start
```bash
docker compose up -d --build
docker compose ps
docker compose logs -f app      # look for: "ai.Mafia ready - database: postgresql, LLM chat: on (...)"
```
Open `https://play.yourdomain.com/api/health`. Expected: `{"ok":true,...,"llm":true,"database":"postgresql"}`.
Then create a game and invite an AI player to confirm chat works. A `LLM call failed` warning in the logs
means a key, model-access or region problem (see the main README).

## 6. Update to a new version
```bash
cd ~/aimafia && git pull
cd deploy && docker compose up -d --build
```
Games in progress are restored from PostgreSQL after the restart (players reconnect automatically).

## 7. Housekeeping
- **Logs:** `docker compose logs --tail 200 app`
- **Backup the database:** `docker compose exec db pg_dump -U mafia aimafia > backup.sql`
- **Stop everything:** `docker compose down` (add `-v` only if you also want to delete the data)
- **OS updates:** `sudo apt update && sudo apt upgrade -y` now and then (Lightsail can also snapshot daily).
- **Cost control:** add an AWS Budget alert; every AI chat line is a Bedrock call.
- **Troubleshooting HTTPS:** `docker compose logs caddy` - almost always DNS not pointing at the IP yet, or
  ports 80/443 closed in the firewall.
