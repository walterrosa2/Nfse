#!/usr/bin/env bash
# Teste de restauração NÃO destrutivo: restaura o dump em um banco temporário e compara contagens.
# Uso: scripts/restore_test.sh backups/db-AAAAMMDD-HHMMSS.dump
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash (Windows): não converter caminhos do container
DUMP="${1:?informe o arquivo .dump}"
DB="${POSTGRES_DB:-nfse}"
USER="${POSTGRES_USER:-nfse}"
TMP="nfse_restore_check"

docker compose exec -T postgres dropdb -U "$USER" --if-exists "$TMP"
docker compose exec -T postgres createdb -U "$USER" "$TMP"
docker compose exec -T postgres pg_restore -U "$USER" -d "$TMP" --no-owner < "$DUMP"

COUNT_SQL="select (select count(*) from clients)||','||(select count(*) from pre_issues)||','||(select count(*) from nfse_issues)||','||(select count(*) from audit_events)"
ORIG=$(docker compose exec -T postgres psql -U "$USER" -d "$DB" -tAc "$COUNT_SQL")
REST=$(docker compose exec -T postgres psql -U "$USER" -d "$TMP" -tAc "$COUNT_SQL")
docker compose exec -T postgres dropdb -U "$USER" "$TMP"

echo "origem   (clientes,pre_emissoes,emissoes,auditoria): $ORIG"
echo "restaur. (clientes,pre_emissoes,emissoes,auditoria): $REST"
# auditoria pode crescer entre backup e teste; as demais contagens devem coincidir
if [ "${ORIG%,*}" = "${REST%,*}" ]; then echo "[restore] OK"; else echo "[restore] DIVERGENCIA"; exit 1; fi
