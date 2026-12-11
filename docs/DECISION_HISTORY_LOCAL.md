# Local decision history

Durable decisions specific to `prodenv` and the reasons behind them. [Maintenance guidance](../AGENTS.md)

## Records

- [LOCAL-0001 · Vulnerability alerts for running containers](#local-0001-vulnerability-alerts-for-running-containers)

## LOCAL-0001 Vulnerability alerts for running containers

- **Status** Accepted
- **Recorded** 2026-12-11
- **Scope** Vulnerability monitoring and alert delivery for deployed Compose services.
- **Evidence** The operator asked for early notice of serious vulnerabilities, one concise phone message, and a linked report for triage. [Initial implementation](https://github.com/taonity/prodenv/commit/599db946f214e56349d578f80fff466678db88c0)

### Context

A vulnerability can be disclosed while a service keeps running the same image. Routine dependency PRs provide update awareness, and urgent findings need a signal the operator can act on from a phone.

The operator reports an Ubuntu VPS with 3 CPUs, 8 GB RAM, and a 150 GB SSD. The local benchmark used about 3.6 GiB for Grype’s database. Repeated image exports share disk I/O with the services and backups, so actual free space and contention matter when judging the scan cost.

### Decision

Use Grype to rescan the image IDs that are actually running. Page on a match in CISA’s Known Exploited Vulnerabilities catalog, or on a critical finding in a service with public exposure or Docker socket access. These rules account for confirmed exploitation and the potential impact of affected services. Group changes into one ntfy message and link to a private report. The operator decides when to mitigate or deploy a fix.

### Consequences

The repository owns the alert rules, deduplication, and report. Exploitwatch offers richer reports, groups urgent messages by CVE, and can read live container files through its default proxy. This VPS needs a single summary and restricted Docker access. Reconsider an off-the-shelf replacement when it supports both. [Exploitwatch alert grouping](https://github.com/marioleal/exploitwatch/blob/v0.1.6/app/policy.py#L1062) · [Exploitwatch Docker access](https://github.com/marioleal/exploitwatch/blob/v0.1.6/docs/security.md#docker-access)

Matching service versions against vendor advisories is cheap. Cataloging the running images also covers distro packages and application dependencies with their own release versions. If exports interfere with production workloads, evaluate caching the package inventory by image ID and checking it against fresh advisory data. [Grype package matching](https://oss.anchore.com/docs/guides/vulnerability/ecosystems/) · [Grype SBOM scanning](https://oss.anchore.com/docs/guides/vulnerability/scan-targets/#sbom-scan-targets)
