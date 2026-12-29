import os
import testinfra.utils.ansible_runner
DOMAIN = os.environ.get("MOLECULE_DOMAIN", "sechost.test")
testinfra_hosts = testinfra.utils.ansible_runner.AnsibleRunner(
    os.environ["MOLECULE_INVENTORY_FILE"]
).get_hosts("ipaservers")


def test_client_service_is_created(host):
    command = f"""echo '123ADMin' | \
    kinit admin > /dev/null && \
    ipa host-find client.{DOMAIN} | \
    grep -c ': client.{DOMAIN}'"""
    with host.sudo():
        cmd = host.run(command)
    assert int(cmd.stdout.rstrip()) >= 1
