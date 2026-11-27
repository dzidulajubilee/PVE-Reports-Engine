"""Parsing and maths in collect.py, and figures worked out from the reporter's own snapshots."""

import datetime as dt

from app import config, db
from app.collect import (
    buckets,
    intervals,
    merge_same_storage,
    newest_kernel,
    nic_link_downs,
    parse_vzdump,
    placeholder_size,
    plain_reason,
    regression,
    replication_failures,
    snap_guests,
    snap_nodes,
    snapshot_coverage,
)

TZ = config.TZ


def test_vzdump_log_gives_each_guests_result():
    lines = [
        "INFO: starting new backup job: vzdump 101 110 --storage backup-nfs",
        "INFO: Starting Backup of VM 101 (qemu)",
        "INFO: Backup started at 2026-11-11 01:00:05",
        "INFO: archive file size: 36.12GB",
        "INFO: Finished Backup of VM 101 (00:01:23)",
        "INFO: Starting Backup of VM 110 (qemu)",
        "INFO: Backup started at 2026-11-11 01:04:00",
        "ERROR: Backup of VM 110 failed - got timeout",
        "INFO: Backup job finished with errors",
    ]
    r = {x["vmid"]: x for x in parse_vzdump(lines, 0, TZ)}
    assert r[101]["ok"] and r[101]["seconds"] == 83 and round(r[101]["size"] / 1e9, 2) == 36.12
    assert r[110]["ok"] is False and r[110]["reason"] == "got timeout"
    assert r[110]["t"] == int(dt.datetime(2026, 11, 11, 1, 4, tzinfo=TZ).timestamp())
    assert plain_reason("got timeout") == "the backup storage didn't answer in time"


def test_cut_off_backup_counts_as_failed():
    r = parse_vzdump(["INFO: Starting Backup of VM 120 (lxc)"], 5, TZ)
    assert r[0]["ok"] is False


def test_newest_installed_kernel():
    versions = [
        {"Package": "proxmox-kernel-6.14.8-2-pve-signed", "CurrentState": "Installed"},
        {"Package": "proxmox-kernel-6.14.11-1-pve-signed", "CurrentState": "Installed"},
        {"Package": "proxmox-kernel-6.17.1-1-pve-signed", "CurrentState": "ConfigFiles"},
        {"Package": "proxmox-ve", "RunningKernel": "6.14.8-2-pve"},
    ]
    assert newest_kernel(versions) == "6.14.11-1-pve"


def test_regression_slope():
    slope, r2 = regression([(0, 10), (86400, 11), (2 * 86400, 12)])
    assert abs(slope * 86400 - 1) < 1e-9 and r2 > 0.99


def test_buckets_are_days_then_weeks():
    s = dt.datetime(2026, 11, 9, tzinfo=TZ)
    assert [b["label"] for b in buckets(s, s + dt.timedelta(days=7))][:2] == ["Mon 9", "Tue 10"]
    assert len(buckets(s, s + dt.timedelta(days=91))) == 13


def test_restarts_and_coverage_from_snapshots():
    t0 = int(dt.datetime(2026, 1, 5, tzinfo=TZ).timestamp())
    with db.tx() as c:
        for i in range(12):
            t = t0 + i * 300
            c.execute("insert into snap_cluster values (?, 1, 1, 1)", (t,))
            uptime = 10000 + i * 300 if i < 6 else (i - 6) * 300 + 60  # restarted between rounds 5 and 6
            c.execute("insert into snap_guest values (?, 130, 'hv-01', 'qemu', 'mail', 'running', ?, 4, 8e9)", (t, uptime))
    g = snap_guests(t0, t0 + 3600)
    assert len(g[130]["restarts"]) == 1
    assert 0.99 <= snapshot_coverage(t0, t0 + 3600) <= 1.0


def test_a_gap_in_the_rounds_ends_a_run():
    # failed rounds at 12:45-13:10 and one at 18:05 are two stretches, not one from 12:45 to 18:10
    rounds = [(t, True) for t in range(0, 1800, 300)] + [(19800, True)]
    assert intervals(rounds) == [(0, 1800), (19800, 20100)]


def test_a_node_still_in_the_cluster_has_stale_stats_not_an_outage():
    t0 = int(dt.datetime(2026, 1, 12, tzinfo=TZ).timestamp())
    with db.tx() as c:
        for i in range(12):
            t = t0 + i * 300
            gone = i in (2, 3)    # dropped out of the cluster
            silent = i in (7, 8)  # in the cluster, but pvestatd didn't update its status
            c.execute("insert into snap_cluster values (?, 1, ?, 3)", (t, 2 if gone else 3))
            c.execute("insert into snap_node values (?, 'hv-02', ?, ?, 0.1, 1, 2)",
                      (t, 0 if gone or silent else 1, None if gone or silent else 9000 + i * 300))
    n = snap_nodes(t0, t0 + 3600)["hv-02"]
    assert n["down"] == [(t0 + 600, t0 + 1200)]
    assert n["stale"] == [(t0 + 2100, t0 + 2700)]


def test_a_link_dropping_on_every_node_is_one_outage():
    from app.extras import link_outages

    links = [{"node": f"hv-0{i}", "rings": [f"10.9.8.{i}", f"10.9.9.{i}"]} for i in (1, 2, 3)]
    raw = [(100, "0", "hv-01", "hv-02"), (100, "0", "hv-02", "hv-01"), (101, "0", "hv-02", "hv-03"),
           (101, "0", "hv-03", "hv-02"), (5000, "0", "hv-03", "hv-01")]
    out = link_outages(raw, ["hv-01", "hv-02", "hv-03"], links)
    assert len(out) == 2
    assert out[0]["every_node"] and out[0]["net"] == "10.9.8.x" and out[0]["others"] == ["1"] and out[0]["pairs"] == 2
    assert not out[1]["every_node"] and out[1]["seen_by"] == ["hv-03"]


def test_replication_failures_come_from_the_logs():
    t0 = int(dt.datetime(2026, 1, 19, tzinfo=TZ).timestamp())
    lines = [
        "201-0: got unexpected replication job error - command 'zfs snapshot tank/vm-201-disk-0@__replicate_201-0_1700__' "
        "failed: got timeout",
        "201-0: got unexpected replication job error - command 'zfs snapshot tank/vm-201-disk-0@__replicate_201-0_1800__' "
        "failed: got timeout",
        "202-1: got unexpected replication job error - command '/usr/bin/ssh -e none -o 'BatchMode=yes' root@192.0.2.9' "
        "failed: exit code 255",
        "command 'zfs destroy tank/vm-203-disk-0@__replicate_203-0_1900__' failed: got timeout",
        "some other error",
    ]
    with db.tx() as c:
        for i, m in enumerate(lines):
            c.execute("insert into logs (t, source, node, level, message) values (?, 'journal', 'hv-01', 'error', ?)",
                      (t0 + i * 60, m))
    f = replication_failures(t0, t0 + 3600)
    assert f["201-0"]["failed"] == 2 and f["201-0"]["reasons"].most_common(1)[0][0] == "zfs snapshot timeouts"
    assert f["202-1"]["failed"] == 1 and "ssh to the target errors" in f["202-1"]["reasons"]
    assert f["203-0"] == {"failed": 0, "cleanup": 1, "reasons": {}, "last": 0}
    assert len(f) == 3


def test_network_ports_going_down_are_counted_per_node_and_port():
    t0 = int(dt.datetime(2026, 1, 26, 9, tzinfo=TZ).timestamp())
    with db.tx() as c:
        for i in range(5):
            c.execute("insert into logs (t, source, node, level, message) values (?, 'journal', 'hv-01', 'warning', ?)",
                      (t0 + i * 60 + (86400 if i == 4 else 0), "igb 0000:03:00.0 enp3s0: Link is down"))
        c.execute("insert into logs (t, source, node, level, message) values (?, 'journal', 'hv-02', 'warning', ?)",
                  (t0, "e1000e 0000:00:1f.6 enp0s31f6: NIC Link is Down"))
    out = nic_link_downs(t0, t0 + 2 * 86400)
    assert [(o["node"], o["nic"], o["count"], o["day_count"]) for o in out] == [("hv-01", "enp3s0", 5, 4),
                                                                                ("hv-02", "enp0s31f6", 1, 1)]


def test_a_made_up_size_is_spotted_only_on_file_level_storage():
    used = 12_345_678_848
    assert placeholder_size("dir", used, used + 2**50)       # rclone's 1 PiB free
    assert placeholder_size("dir", used, 1125912252521470)  # the same, as Proxmox prints it (15 digits)
    assert placeholder_size("cifs", used, used + 2**40)
    assert not placeholder_size("dir", used, used + 2**50 - 2**24)  # a real filesystem
    assert not placeholder_size("dir", used, used + 2**30)   # too small to be a placeholder
    assert not placeholder_size("lvmthin", 1, 1 + 2**40)     # block storage reports its real size
    assert not placeholder_size("dir", 0, 2**40)             # an empty or unread figure


def test_the_same_figures_on_every_node_become_one_row():
    def row(node, used, total, shared=False):
        return {"name": "share", "node": node, "shared": shared, "used": used, "total": total, "active": True,
                "nodes": [node]}

    out = merge_same_storage([row("hv-01", 5, 10), row("hv-02", 5, 10), row("hv-03", 5, 10)], 3)
    assert len(out) == 1 and out[0]["node"] == "all 3 nodes" and out[0]["same_on"] == 3
    out = merge_same_storage([row("hv-01", 5, 10), row("hv-02", 5, 10), row("hv-03", 5, 10)], 4)
    assert out[0]["node"] == "hv-01, hv-02, hv-03"
    assert len(merge_same_storage([row("hv-01", 5, 10), row("hv-02", 6, 10)], 2)) == 2  # one differs: kept apart


def test_backfill_reads_past_journals_once():
    from app import snapshot

    now = int(dt.datetime(2026, 3, 20, 12, tzinfo=TZ).timestamp())

    class Api:
        def get(self, path, **kw):
            if path == "/cluster/status":
                return [{"type": "node", "name": "pve-a", "online": 1}]
            if path == "/cluster/log":
                return [{"time": now - 3 * 86400, "node": "pve-a", "pri": 3, "tag": "pve-ha-crm", "msg": "fencing node"},
                        {"time": now - 90 * 86400, "node": "pve-a", "pri": 3, "tag": "x", "msg": "too old"}]
            if path.endswith("/journal"):
                day = dt.datetime.fromtimestamp(kw["since"], TZ)
                return ["cursor-a", f"{day:%b %d} 03:12:01 pve-a corosync[812]: [KNET] link: host: 2 link: 0 is down",
                        f"{day:%b %d} 03:12:02 pve-a sshd[1]: accepted login", "cursor-b"]
            raise AssertionError(path)

    kept, problems = snapshot.backfill(Api(), 7, now=now)
    assert kept == 8 and problems == []  # 7 corosync lines and one cluster log entry; sshd and the old entry dropped
    again, _ = snapshot.backfill(Api(), 7, now=now)
    assert again == 0
    assert int(db.get_state("logs_from")) <= now - 6 * 86400


def test_apparmor_audit_noise_is_dropped():
    from app import snapshot

    now = int(dt.datetime(2026, 3, 20, 12, tzinfo=TZ).timestamp())
    lines = ['Mar 19 03:00:01 pve-a kernel: audit: type=1400 audit(1773890401.123:42): apparmor="DENIED" '
             'operation="change_onexec" class="file" info="label not found" error=-22 profile="unconfined"',
             "Mar 19 03:00:02 pve-a kernel: ata3: SATA link down (SStatus 0 SControl 300)"]
    assert snapshot._store_journal("pve-a", lines, now) == 1


def test_logged_quorum_events_are_facts_outside_recordings():
    from app.collect import logged_events

    t0 = int(dt.datetime(2026, 2, 2, tzinfo=TZ).timestamp())
    with db.tx() as c:
        for node in ("pve-a", "pve-b"):  # both nodes log the same loss: one event
            c.execute("insert into logs values (?, 'journal', ?, 'warning', 'pmxcfs', '[status] notice: node lost quorum')",
                      (t0 + 100, node))
        c.execute("insert into logs values (?, 'journal', 'pve-a', 'info', 'pmxcfs', '[status] notice: node has quorum')",
                  (t0 + 700,))
        c.execute("insert into logs values (?, 'journal', 'pve-a', 'warning', 'pmxcfs', '[status] notice: node lost quorum')",
                  (t0 + 5000,))
    ev = logged_events(t0, t0 + 86400)
    assert [e["kind"] for e in ev] == ["lost", "back", "lost"] and ev[0]["nodes"] == ["pve-a", "pve-b"]
    assert [e["kind"] for e in logged_events(t0, t0 + 86400, recorded=[(t0 + 4000, t0 + 6000)])] == ["lost", "back"]


def test_pbs_groups_cover_every_namespace():
    from app.collect import pbs_groups

    class S:
        def pbs_get(self, path, **kw):
            if path == "/admin/datastore":
                return [{"store": "main"}]
            if path.endswith("/namespace"):
                return [{"ns": ""}, {"ns": "Production"}]
            if path.endswith("/groups"):
                return [{"backup-type": "vm", "backup-id": "100" if kw.get("ns") == "Production" else "200",
                         "last-backup": 1}]
            raise AssertionError(path)

    assert sorted(g["backup-id"] for g in pbs_groups(S())) == ["100", "200"]
