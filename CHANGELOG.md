# Changelog

## Unreleased

## 1.1.0 (4 Dec 2026)

Clearer Needs attention, replication failures from the node logs, and page-layout fixes. No new permissions:
update with `git pull && ./install.sh`.

### Changed
- Needs attention ranks warnings by how serious they are: network and cluster faults first, then gaps in backups
  and replication, then room running out, then one guest's restart and routine upkeep.
- Trends count guest backups, as the front page does, instead of backup tasks.
- A node's memory peak is flagged from 85%, the point where the capacity page starts giving advice.
- Corosync link drops logged close together become one outage; a link dropping on every node at once is named as
  its network going down, and the report says whether another link kept the cluster together.
- Storage that reports the same used and total bytes on several nodes, without being marked shared, is one row
  naming those nodes.

### Added
- Replication failures of the period, from the node logs: Proxmox clears a job's fail count once it syncs again,
  so a week of failures used to read as all in sync. Health, Needs attention and a Failed column in the
  replication table show them; runs that synced but left their old snapshot behind are listed apart.
- Needs attention: network ports the kernel logged going down, resource pressure peaks of 90% or more, and any
  error logged 20 times or more that no other section covers.
- Node stats: a node that stayed in the cluster but whose stats stopped updating (pvestatd stuck, often on an
  unreachable storage) is reported as such, not as down.
- Storage that is enabled but not available is shown and flagged instead of left out.

### Fixed
- Errors in the logs and Failed tasks: a long message with no spaces, such as a task ID, no longer pushes the table
  past the right margin and cuts its text off; it wraps inside its column. The sample data now includes such a line.
- A node counted as down only when it left the cluster or restarted, not when its status in
  /cluster/resources went stale.
- "No answer" and other stretches built from 5-minute rounds no longer run across gaps between them: two short
  outages hours apart no longer add up to one long one.
- Mounts that report a made-up size (rclone and other cloud-drive mounts report 1 PiB free) show their used space
  only, with no percentage, forecast or warning.
- Replication jobs without a schedule show Proxmox's default, */15.
- The Certificates table flows across pages when it is long, like the other tables.
- Original look: the "Also" line under Needs attention is capped instead of listing every remaining item.
- Original look: the dots beside "Needs attention" items now sit next to their text instead of drifting down the page.
- Rack and Pulse looks: the last table column has space on its right, so text no longer runs into the edge of the header bar.

## 1.0.0 (18 Nov 2026)

The first release: scheduled PDF reports for Proxmox VE, from a single node to a cluster.

### Reports
- Weekly, monthly, quarterly and custom reports, each made as a full report and a one-page summary from one data
  collection. Weekly reports are made on the day you choose and cover the 7 days before it.
- Four main areas: capacity, VMs and containers, backups, and cluster health. Twelve optional sections, each
  switchable in Settings: failed tasks, trends, certificates, disks inside guests, sign-ins and firewall,
  resource pressure, backup jobs and coverage, replication, network traffic, pools and tags, cluster network,
  storage detail. Optional Proxmox Backup Server section, including backups in namespaces.
- Plain-language summaries and Needs attention, written by rules from the data: most serious first, thresholds
  and trends, plain reasons for failed backups, comparisons only when both periods have enough data.
- Recorded facts only: availability comes from the reporter's own 5-minute recordings, node uptime counters and
  events the nodes logged, never from an estimate. Gaps are labelled as such.
- Works out the setup on every report: a standalone node reads as a server, a cluster gets quorum and per-node
  views; Ceph, ZFS, HA, replication and the backup server appear only where present.
- Past logs: node journals and the cluster log can be read back on install, from Settings or the command line.

### Looks
- Six report looks (Logbook, Original, Briefing, Ledger, Rack, Pulse), each with its own style on every page and
  its own accent colour. Status colours stay the same in all of them.
- Preview all pages: Settings opens the whole report in any look and accent, from the latest figures.
- Every PDF is checked for page-flow problems and laid out again when needed.

### Portal and security
- The portal's own accounts with Viewer, Operator and Admin roles, a one-time setup code for the first admin,
  scrypt password hashing, lockout, sessions that end on a password or role change, and an audit log.
- Read-only Proxmox and PBS tokens; certificates checked by fingerprint or CA before the token is sent; failover
  between nodes, with a hint in Settings for nodes not listed.
- HTTPS through nginx 1.31.9 (fixes the 2026 "nginx2root" CVEs) with HTTP/2 and HTTP/3 off; PDF rendering may
  load only the bundled fonts and the uploaded logo.
- Installer for any user (uses sudo when needed); the reporter never runs as root.
