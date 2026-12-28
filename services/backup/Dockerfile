# Nightly encrypted backups. Same image as the database, so that the tools always match its version.
FROM pgvector/pgvector:pg16
COPY --chmod=755 services/backup/backup.sh /usr/local/bin/backup
ENV TZ=Asia/Kolkata GNUPGHOME=/tmp/gnupg
HEALTHCHECK --interval=30s --timeout=10s --start-period=600s --start-interval=3s CMD ["backup", "healthy"]
ENTRYPOINT ["backup"]
CMD ["schedule"]
