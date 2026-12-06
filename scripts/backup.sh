#!/usr/bin/env bash
# Backup do PostgreSQL e dos XML (DPS/NFS-e) da stack Docker. Retenção padrão: 90 dias.
# Uso: scripts/backup.sh [diretorio_destino]   (executar na raiz do projeto)
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash (Windows): não converter caminhos do container
DEST="${1:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-90}"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DEST"

DB="${POSTGRES_DB:-nfse}"
USER="${POSTGRES_USER:-nfse}"

echo "[backup] PostgreSQL -> $DEST/db-$STAMP.dump"
docker compose exec -T postgres pg_dump -U "$USER" -d "$DB" -Fc > "$DEST/db-$STAMP.dump"

echo "[backup] XML -> $DEST/xml-$STAMP.tar.gz"
docker compose exec -T backend tar -C /var/lib/nfse -czf - xml > "$DEST/xml-$STAMP.tar.gz"

# Integridade mínima: arquivos não vazios e dump legível
test -s "$DEST/db-$STAMP.dump"
docker compose exec -T postgres pg_restore --list < "$DEST/db-$STAMP.dump" > /dev/null

echo "[backup] Removendo backups com mais de $RETENTION_DAYS dias"
find "$DEST" -maxdepth 1 -type f \( -name 'db-*.dump' -o -name 'xml-*.tar.gz' \) -mtime +"$RETENTION_DAYS" -print -delete

echo "[backup] OK: $STAMP"
