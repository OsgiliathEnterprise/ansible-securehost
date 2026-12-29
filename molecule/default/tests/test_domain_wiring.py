import os
import testinfra.utils.ansible_runner
import re

DOMAIN = os.environ.get("MOLECULE_DOMAIN", "sechost.test")


testinfra_hosts = testinfra.utils.ansible_runner.AnsibleRunner(
    os.environ["MOLECULE_INVENTORY_FILE"]
).get_hosts("ipaclients")


def test_etc_hosts_has_idm_entry(host):
    command = f"""grep -c 'idm.{DOMAIN}' /etc/hosts"""
    with host.sudo():
        cmd = host.run(command)
    assert cmd.rc == 0
    assert int(cmd.stdout.rstrip()) >= 1


def test_dns_delegated_to_resolved(host):
    command = """readlink /etc/resolv.conf"""
    with host.sudo():
        cmd = host.run(command)
    assert 'stub-resolv.conf' in cmd.stdout


def _idm_ip_from_hosts(hosts):
    for ln in hosts.splitlines():
        if f'idm.{DOMAIN}' in ln and not ln.lstrip().startswith('#'):
            return ln.split()[0]
    raise AssertionError(f'no idm.{DOMAIN} entry in /etc/hosts')


def test_resolved_head_conf_public_fallback_only(host):
    # Contract (openspec scope-private-dns-to-idm): the global drop-in carries
    # ONLY the public fallback — one DNS= line, no Domains=, no IDM address.
    # The private zones live on the link.
    with host.sudo():
        content = host.file(
            '/etc/systemd/resolved.conf.d/head.conf').content.decode()
        hosts = host.file('/etc/hosts').content.decode()
    idm_ip = _idm_ip_from_hosts(hosts)
    dns_lines = [ln.strip() for ln in content.splitlines()
                 if ln.strip().startswith('DNS=')]
    assert dns_lines == ['DNS=8.8.8.8'], content
    domains = [ln.strip() for ln in content.splitlines()
               if ln.strip().startswith('Domains=')]
    assert not domains, content
    assert idm_ip not in content, content


def test_link_binds_private_zones_to_idm(host):
    # The private namespace must reach the IDM server ONLY: the connection
    # attached to the default-route device carries the IDM IP in ipv4.dns,
    # route-only (~) company domain and reverse zone in ipv4.dns-search, and
    # ignore-auto-dns. Device and profile are discovered at runtime so the
    # assertion holds on any NIC name/topology.
    with host.sudo():
        hosts = host.file('/etc/hosts').content.decode()
        dev = host.check_output(
            "ip route show default | awk '{print $5; exit}'").strip()
        assert dev, 'no default route device found'
        conn = host.check_output(
            'nmcli -g GENERAL.CONNECTION device show %s' % dev
        ).strip().splitlines()[0]
        assert conn and conn != '--', \
            'no NetworkManager connection on %s' % dev
        # -g (get-values) implies terse; adding -t is a duplicate-option error.
        # Lists come back comma-joined — normalize ';' and ',' to spaces.
        out = host.check_output(
            'nmcli -g ipv4.dns,ipv4.dns-search,ipv4.ignore-auto-dns '
            'connection show "%s"' % conn)
    idm_ip = _idm_ip_from_hosts(hosts)
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    assert len(lines) >= 3, out
    # -t variants prefix lines with "field:"; --get-values ones do not —
    # accept both.
    vals = []
    fields = ('ipv4.dns', 'ipv4.dns-search', 'ipv4.ignore-auto-dns')
    for field, line in zip(fields, lines):
        vals.append(
            line[len(field) + 1:] if line.startswith(field + ':') else line)
    dns = vals[0].replace(';', ' ').replace(',', ' ').split()
    assert dns == [idm_ip], (vals, idm_ip)
    search = vals[1].replace(';', ' ').replace(',', ' ').split()
    assert f'~{DOMAIN}' in search, vals
    assert any(d.startswith('~') and d.endswith('.in-addr.arpa')
               for d in search), vals
    assert vals[2] == 'yes', vals


def _parse_resolvectl(out):
    # 'resolvectl dns'/'domain' render a leading Global: header (values may
    # wrap on continuation lines), then one '<idx> (<dev>): <values…>' per
    # link. Fedora/systemd writes 'Link 2 (enp0s5): …' behind a 'Link '
    # header; older variants write 'Link: 2 …'. Returns (per_dev, global).
    per_dev, glob, current = {}, [], 'Global'
    for raw in out.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r'^Link[:]?\s+(\d+)\s*\(([^)]+)\):\s*(.*)$', line)
        if m:
            current = m.group(2)
            per_dev.setdefault(current, [])
            per_dev[current] += m.group(3).replace(
                ';', ' ').replace(',', ' ').split()
            continue
        if line.startswith('Global'):
            current = 'Global'
            head = line.split(':', 1)[1] if ':' in line else ''
            glob += head.replace(';', ' ').replace(',', ' ').split()
            continue
        target = glob if current == 'Global' else per_dev[current]
        target += line.replace(';', ' ').replace(',', ' ').split()
    return per_dev, glob


def test_resolved_live_state_scoped(host):
    # Live-daemon counterpart of test_link_binds_private_zones_to_idm (which
    # reads the STORED profile): an activation that no-ops on an already-
    # active connection leaves the running resolver un-scoped under a
    # correct-looking profile (the freeipa_server CI defect class), so the
    # RUNNING state is asserted too — but SCOPED. Bound link: live DNS is
    # exactly the stored (IDM) server and live domains exactly the stored
    # route-only (~) set — a retained DHCP resolver or an unpushed profile
    # shows up here. Global: carries the public fallback from head.conf and
    # NO route-only domain, and never the IDM address unscoped. NEVER assert
    # an exact global DNS set: the platform DHCP resolver legitimately joins
    # the default pool (containment only).
    with host.sudo():
        hosts = host.file('/etc/hosts').content.decode()
        head = host.file(
            '/etc/systemd/resolved.conf.d/head.conf').content.decode()
        dev = host.check_output(
            "ip route show default | awk '{print $5; exit}'").strip()
        assert dev, 'no default route device found'
        conn = host.check_output(
            'nmcli -g GENERAL.CONNECTION device show %s' % dev
        ).strip().splitlines()[0]
        assert conn and conn != '--', \
            'no NetworkManager connection on %s' % dev
        stored_dns = host.check_output(
            'nmcli -g ipv4.dns connection show "%s"' % conn).strip()
        stored_search = host.check_output(
            'nmcli -g ipv4.dns-search connection show "%s"' % conn).strip()
        dns_out = host.check_output('resolvectl dns')
        domain_out = host.check_output('resolvectl domain')

    idm_ip = _idm_ip_from_hosts(hosts)
    fallbacks = []
    for ln in head.splitlines():
        if ln.strip().startswith('DNS='):
            fallbacks += ln.split('=', 1)[1].replace(';', ' ').split()
    assert fallbacks, 'head.conf carries no DNS= fallback: %s' % head

    live_dns, global_dns = _parse_resolvectl(dns_out)
    live_domains, global_domains = _parse_resolvectl(domain_out)

    # Bound link: sole responder for the private namespaces, as stored.
    assert dev in live_dns, \
        'bound link %s absent from resolvectl dns:\n%s' % (dev, dns_out)
    expected_dns = set(
        stored_dns.replace(';', ' ').replace(',', ' ').split())
    assert expected_dns == {idm_ip}, (stored_dns, idm_ip)
    assert set(live_dns[dev]) == expected_dns, (live_dns[dev], stored_dns)
    expected_domains = set(
        stored_search.replace(';', ' ').replace(',', ' ').split())
    assert expected_domains, \
        'profile carries no route-only domains: %s' % stored_search
    assert all(d.startswith('~') for d in expected_domains), expected_domains
    assert set(live_domains.get(dev, [])) == expected_domains, \
        (live_domains.get(dev), expected_domains)

    # Global pool: the head.conf fallback is live, no route-only domain and
    # no unscoped IDM address ever reach it.
    for addr in fallbacks:
        assert addr in global_dns, \
            ('head.conf fallback missing from live global DNS', addr,
             dns_out)
    route_only_global = [d for d in global_domains if d.startswith('~')]
    assert not route_only_global, \
        ('route-only domain leaked into the global pool', domain_out)
    assert idm_ip not in global_dns, \
        ('IDM server present unscoped in the resolved global pool', dns_out)
