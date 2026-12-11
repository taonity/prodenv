# Manual post-deployment steps

Run these from the VPS checkout once the main stack is running. Use the deployed project name and Compose files for the `docker compose` commands.

## Vulnerability notifications

When enabling vulnerability scanning, create the ntfy publisher once. [ntfy access control](https://docs.ntfy.sh/config/#access-control)

```sh
docker compose exec ntfy ntfy user add vulnerability-publisher
docker compose exec ntfy ntfy access vulnerability-publisher prodenv-security write-only
docker compose exec ntfy ntfy token add vulnerability-publisher
```

Set `PRODENV_VULNERABILITY_NTFY_TOKEN` in `logging/vulnerability-scan/.env` for the scanner’s next recreation. If your reader account needs topic access, replace `YOUR_NTFY_USER` below with its username. Subscribe to `prodenv-security` on your phone and use the same account to open the report. [Security report](https://ntfy.taonity.org/security-report)

```sh
docker compose exec ntfy ntfy access YOUR_NTFY_USER prodenv-security read-only
```

## Host health monitoring

On a new Debian or Ubuntu VPS, install the host timer after Compose creates the metrics volume.

```sh
sudo sh logging/host-health/install.sh
```

## Certificate renewal

Use `crontab -e` on the VPS account with Docker access. Add this entry once, substituting the VPS checkout path. The command renews the certificate and reloads Nginx after Certbot succeeds. [Compose run](https://docs.docker.com/reference/cli/docker/compose/run/)

```cron
0 */6 * * * cd /absolute/path/to/prodenv && docker compose run --rm --no-deps -T certbot && docker exec nginx nginx -s reload
```

For backup verification and recovery procedures, see [Backups](../backup/README.md#restore-verification).
