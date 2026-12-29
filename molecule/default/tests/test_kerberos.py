import os
import testinfra.utils.ansible_runner

DOMAIN = os.environ.get("MOLECULE_DOMAIN", "sechost.test")
REALM = DOMAIN.upper()

testinfra_hosts = testinfra.utils.ansible_runner.AnsibleRunner(
    os.environ["MOLECULE_INVENTORY_FILE"]
).get_hosts("ipaclients")


def test_kerberos_kinit_succeeds(host):
    command = """echo '123ADMin' | \
    kinit admin > /dev/null"""
    with host.sudo():
        cmd = host.run(command)
    assert cmd.rc == 0


def test_kerberos_ticket_valid(host):
    command = """echo '123ADMin' | \
    kinit admin > /dev/null && \
    klist"""
    with host.sudo():
        cmd = host.run(command)
    assert cmd.rc == 0
    assert REALM in cmd.stdout


def test_client_keytab_present(host):
    command = """test -e /etc/krb5.keytab -o -e /var/lib/krb5.keytab"""
    with host.sudo():
        cmd = host.run(command)
    assert cmd.rc == 0


def test_krb5_conf_has_realm(host):
    command = f"""test -e /etc/krb5.conf && \
    grep -c '{REALM}' /etc/krb5.conf"""
    with host.sudo():
        cmd = host.run(command)
    assert cmd.rc == 0
    assert int(cmd.stdout.rstrip()) >= 1
