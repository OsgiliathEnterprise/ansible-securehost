import os
import testinfra.utils.ansible_runner

DOMAIN = os.environ.get("MOLECULE_DOMAIN", "sechost.test")
REALM = DOMAIN.upper()

testinfra_hosts = testinfra.utils.ansible_runner.AnsibleRunner(
    os.environ["MOLECULE_INVENTORY_FILE"]
).get_hosts("ipaclients")


def test_ipa_installed_on_client(host):
    command = """ipa --version | grep -c 'API_VERSION'"""
    cmd = host.run(command)
    assert '1' in cmd.stdout


def test_ipa_realm_configured_client(host):
    command = f"""cat /etc/ipa/default.conf | \
    grep -c 'realm = {REALM}'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_ipa_domain_configured_client(host):
    command = f"""cat /etc/ipa/default.conf | \
    grep -c 'domain = {DOMAIN}'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_rpc_uri_configured_client(host):
    command = f"""cat /etc/ipa/default.conf | \
    grep -c 'xmlrpc_uri = https://idm.{DOMAIN}/ipa/xml'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout


def test_client_reach_idm(host):
    command = f"""resolvectl status | \
    grep -c '{DOMAIN}'"""
    with host.sudo():
        cmd = host.run(command)
    assert '1' in cmd.stdout
