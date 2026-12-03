import pytest

from ..util.util import get_ansible, get_variable

testinfra_runner, testinfra_hosts = get_ansible()


def check_ansible_os_family(host):
    if get_variable(host, "ansible_os_family", True) != "Debian":
        pytest.skip("ansible_os_family mismatch")


def test_cleanup_timer(host):
    check_ansible_os_family(host)

    if not get_variable(host, "cleanup_unattended_upgrades"):
        pytest.skip("cleanup_unattended_upgrades is not True")

    for timer_name in ["apt-daily-upgrade.timer", "apt-daily.timer"]:
        # service_facts only lists service units; ask systemd for the timer.
        cmd = host.run(f"systemctl list-unit-files --no-legend {timer_name}")
        if timer_name not in cmd.stdout.split():
            continue

        timer = host.service(timer_name)
        assert not timer.is_enabled, f"{timer_name} should not be enabled"
        assert not timer.is_running, f"{timer_name} should not be running"
