#!/bin/bash
# Starts Twiggy, or updates it to the newest version. Run on the server:
#   sudo bash /srv/twiggy/deploy/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

# All in one function, so bash has read the whole file before "git pull" may replace it.
main() {
if [ ! -f .env ]; then
  read -rp "Domain, such as twiggy-genie.duckdns.org: " domain
  read -rsp "Bedrock API key (hidden while you paste): " bedrock; echo
  read -rsp "Groq API key (hidden while you paste): " groq; echo
  # Only root may read the file, from the first moment it exists.
  (umask 077; cat > .env <<VALUES
DOMAIN=$domain
POSTGRES_PASSWORD=$(openssl rand -hex 24)
BEDROCK_API_KEY=$bedrock
GROQ_API_KEY=$groq
VALUES
  )
fi

git pull --ff-only
docker compose -f docker-compose.prod.yml up -d --build --wait
docker image prune -f > /dev/null

domain=$(grep '^DOMAIN=' .env | cut -d= -f2)
echo "Waiting for the HTTPS certificate..."
for _ in $(seq 30); do
  if curl -fsS "https://$domain/health" 2> /dev/null; then
    echo; echo "Twiggy is live: https://$domain"
    exit 0
  fi
  sleep 3
done
echo "The server runs, but https://$domain does not answer yet."
echo "Does the domain point to this server, and are ports 80 and 443 open? Caddy says:"
docker compose -f docker-compose.prod.yml logs --tail 20 caddy
exit 1
}

main
