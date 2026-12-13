# Upgrade the monitoring stack

On the VPS, check out the new commit, then run this guide before starting or recreating any containers. Allow for a short monitoring outage and enough disk space for the Grafana, Loki, and Prometheus backups. Use the same Compose project name, files, environment, and profiles as the existing deployment.

## 1. Save the old state

The old containers still hold Grafana and Loki's local state. The commands below find Promtail by container ID because the new Compose file defines Alloy in its place. The Prometheus backup is for rollback because Prometheus 2.47 cannot read data written by Prometheus 3. [Prometheus downgrade guidance](https://prometheus.io/docs/prometheus/latest/migration/#tsdb-format-and-downgrade)

The rollback revision below is the commit immediately before the monitoring upgrade. Substitute the last revision deployed on your VPS if it differs.

```bash
backup_dir=$(mktemp -d "$HOME/prodenv-monitoring.XXXXXX")
(
  set -euo pipefail
  test -n "$backup_dir"
  umask 077
  printf '%s\n' 4e439587ee39e9a7f42a0863ae201901ce320a44 > "$backup_dir/revision"
  promtail_ids=$(docker compose ps -a --orphans --format '{{.Service}} {{.ID}}' |
    awk '$1 == "promtail" { print $2 }')
  for container in $promtail_ids; do
    docker stop -t 120 "$container"
  done
  docker compose stop -t 120 grafana loki prometheus
  for entry in grafana:/var/lib/grafana loki:/loki prometheus:/prometheus; do
    service=${entry%%:*}
    data_dir=${entry#*:}
    container=$(docker compose ps -aq "$service")
    test -n "$container"
    docker cp "$container:$data_dir/." - > "$backup_dir/$service.tar"
    test -s "$backup_dir/$service.tar"
    tar -tf "$backup_dir/$service.tar" >/dev/null
  done
  printf 'Saved monitoring state in %s\n' "$backup_dir"
)
```

Continue after all three archives verify.

## 2. Create and populate the new volumes

Run the following in the same shell, or set `backup_dir` to the path printed in step 1. Creating Grafana and Loki without starting them lets you restore their state before either service writes to its new volume.

```bash
(
  set -eu
  test -s "$backup_dir/grafana.tar"
  test -s "$backup_dir/loki.tar"
  docker compose up --no-start --no-deps --build grafana loki
  for entry in grafana:/var/lib/grafana loki:/loki; do
    service=${entry%%:*}
    data_dir=${entry#*:}
    container=$(docker compose ps -aq "$service")
    test -n "$container"
    docker run --rm -i --volumes-from "$container" alpine:3.24 \
      tar -xpf - -C "$data_dir" < "$backup_dir/$service.tar"
  done
)
```

Continue after both restores succeed. Prometheus reuses its existing volume, and Loki's S3 objects stay in the existing `minio-data` volume. [Compose creation options](https://docs.docker.com/reference/cli/docker/compose/up/)

## 3. Start and verify

1. Run your normal Compose deployment with `--build` so the local images receive their package updates. Keep the old Promtail container stopped.
2. In Grafana, open an existing dashboard, query logs and metrics from before the upgrade, and check that new data arrives. Verify that `up{job="alloy"}` returns `1`. Alloy can replay retained Docker logs on its first start. [Alloy Docker log positions](https://grafana.com/docs/alloy/latest/reference/components/loki/loki.source.docker/#component-behavior)
3. If the vulnerability scanner is enabled, run a [manual scan](../logging/vulnerability-scan/README.md) against the new images. Keep the archives through validation.

## Rollback

Stop Alloy, Grafana, Loki, and Prometheus before switching to the revision saved in `revision`. Use a Compose override with fresh data volumes at `/var/lib/grafana`, `/loki`, and `/prometheus`. Create the old containers without starting them and restore the three archives using the same `tar` procedure before starting the old stack and Promtail. The restored local state reflects the time of the backup.
