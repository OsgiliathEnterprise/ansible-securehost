import os
import testinfra.utils.ansible_runner
DOMAIN = os.environ.get("MOLECULE_DOMAIN", "sechost.test")
testinfra_hosts = testinfra.utils.ansible_runner.AnsibleRunner(
    os.environ["MOLECULE_INVENTORY_FILE"]
).get_hosts("ipaclients")


def test_ca_anchor_installed(host):
    command = """test -s /etc/pki/ca-trust/source/anchors/ipa-ca.pem"""
    with host.sudo():
        cmd = host.run(command)
    assert cmd.rc == 0


def test_idm_cert_chain_validates(host):
    command = f"""echo | openssl s_client -connect idm.{DOMAIN}:443 \
    -servername idm.{DOMAIN} 2>/dev/null | \
    grep -c 'Verify return code: 0'"""
    with host.sudo():
        cmd = host.run(command)
    assert cmd.rc == 0
    assert int(cmd.stdout.rstrip()) >= 1
