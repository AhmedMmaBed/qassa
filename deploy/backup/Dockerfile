# Backup of the live database and uploaded files (docs/security/BACKUP_AND_DISASTER_RECOVERY.md). Same PostgreSQL as production,
# so that pg_dump matches it and a restore can be tried inside this container.
FROM postgres:16@sha256:a58e0deb74f7f4e9241cabc21dc18b9ba9d1e6d311fe099edbfd52fc8692c811
RUN apt-get update && apt-get install -y --no-install-recommends age python3-boto3 ca-certificates && rm -rf /var/lib/apt/lists/*
COPY qassa_backup.py /usr/local/bin/qassa-backup
RUN chmod 755 /usr/local/bin/qassa-backup && mkdir -p /work /trial && chown postgres /work /trial && chmod 700 /work /trial
USER postgres
ENTRYPOINT []
HEALTHCHECK NONE
CMD ["qassa-backup", "serve"]
