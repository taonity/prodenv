FROM postgres:16.16-alpine

RUN apk add --no-cache python3 restic
COPY backup/retained /retained-worker
COPY backup/scripts/project-running.sh /scripts/project-running.sh
COPY backup/scripts/validate-staging.sh backup/scripts/validate-export.sh /scripts/

ENTRYPOINT ["python3", "/retained-worker/worker.py"]
