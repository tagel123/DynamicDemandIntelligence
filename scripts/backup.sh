#!/bin/sh
# Nightly backup (NFR5). Run from cron on the host:
#   0 1 * * * cd /opt/ddi && ./scripts/backup.sh
# Restore test: docker compose exec db pg_restore -U ddi -d ddi_restore_test /backups/<file>
set -eu
STAMP=$(date +%Y%m%d-%H%M)
docker compose exec -T db pg_dump -U ddi -Fc ddi > "backups/ddi-$STAMP.dump"
find backups -name 'ddi-*.dump' -mtime +30 -delete
echo "backup written: backups/ddi-$STAMP.dump"
