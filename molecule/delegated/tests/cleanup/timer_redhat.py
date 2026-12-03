import pytest

from ..util.util import get_ansible, get_variable

testinfra_runner, testinfra_hosts = get_ansible()


def check_ansible_os_family(host):
    if get_variable(host, "ansible_os_family", True) != "RedHat":
        pytest.skip("ansible_os_family mismatch")


def test_cleanup_timer(host):
    check_ansible_os_family(host)

    for timer_name in ["dnf-makecache.timer"]:
        # service_facts only lists service units; ask systemd for the timer.
        cmd = host.run(f"systemctl list-unit-files --no-legend {timer_name}")
        if timer_name not in cmd.stdout.split():
            continue

        timer = host.service(timer_name)
        assert not timer.is_enabled, f"{timer_name} should not be enabled"
        assert not timer.is_running, f"{timer_name} should not be running"
