import time

import pytest

from .util.util import get_ansible, get_variable

testinfra_runner, testinfra_hosts = get_ansible()


def test_install_type(host):
    assert get_variable(host, "docker_compose_install_type") == "package"


def test_systemd(host):
    f = host.file("/etc/systemd/system/docker-compose@.service")
    assert f.exists
    assert f.is_file
    assert f.user == "root"
    assert f.group == "root"
    assert f.mode == 0o644

    service_user = get_variable(host, "docker_compose_service_user")
    assert f"User={service_user}" in f.content_string


COMPOSE_TEST_PROJECT = "molecule_compose_test"
COMPOSE_TEST_UNIT = f"docker-compose@{COMPOSE_TEST_PROJECT}"


def _wait_until_running(host, container, timeout=120):
    for _ in range(timeout):
        state = host.run(f"docker inspect -f '{{{{.State.Status}}}}' {container}")
        if state.stdout.strip() == "running":
            return
        time.sleep(1)
    raise AssertionError(f"{container} is not running after {timeout}s")


def _systemctl(host, action):
    # systemctl only says that the unit failed; the reason is in its journal.
    result = host.run(f"systemctl {action} {COMPOSE_TEST_UNIT}")
    if result.rc != 0:
        journal = host.run(
            f"journalctl -u {COMPOSE_TEST_UNIT} --no-pager -n 50 -o short-precise"
        )
        raise AssertionError(
            f"systemctl {action} {COMPOSE_TEST_UNIT} failed:\n"
            f"{result.stderr}\n{journal.stdout}"
        )


def test_compose_service_stops_cleanly(host):
    # docker compose exits with 130 when the unit stops it. That is how the
    # service ends, not a failure: the unit has to end up inactive, not failed.
    with host.sudo():
        _systemctl(host, "start")
        _wait_until_running(host, COMPOSE_TEST_PROJECT)
        _systemctl(host, "stop")
        state = host.run(f"systemctl is-failed {COMPOSE_TEST_UNIT}")
        assert state.stdout.strip() == "inactive"


def test_compose_service_start_waits_for_the_service(host):
    # The unit is active only once compose has created the containers and
    # they are healthy, so whatever runs compose next does not overlap it.
    with host.sudo():
        _systemctl(host, "start")
        health = host.run(
            f"docker inspect -f '{{{{.State.Health.Status}}}}' {COMPOSE_TEST_PROJECT}"
        )
        assert health.stdout.strip() == "healthy"
        host.run(f"systemctl stop {COMPOSE_TEST_UNIT}")


def test_compose_service_restart_does_not_race_compose(host):
    # The service roles restart the unit after a new image is configured and
    # then run "docker compose up -d" at once. Before the start waited, the
    # two recreated the same container concurrently: "Conflict. The container
    # name ... is already in use".
    compose_file = f"/opt/{COMPOSE_TEST_PROJECT}/compose.yaml"
    with host.sudo():
        _systemctl(host, "start")
        for image in ("busybox:1.37.0", "busybox:1.36.1"):
            host.run(f"sed -i 's#image: .*#image: {image}#' {compose_file}")
            _systemctl(host, "restart")
            up = host.run(
                f"docker compose --project-directory /opt/{COMPOSE_TEST_PROJECT} up -d"
            )
            assert up.rc == 0, up.stderr
            assert host.service(COMPOSE_TEST_UNIT).is_running
        # The container's output from its start on is in the journal.
        journal = host.run(f"journalctl -u {COMPOSE_TEST_UNIT} --no-pager -o cat")
        assert "molecule-compose-started" in journal.stdout
        host.run(f"systemctl stop {COMPOSE_TEST_UNIT}")


def test_osism_target(host):
    f = host.file("/etc/systemd/system/osism.target")
    assert f.exists
    assert f.is_file
    assert f.mode == 0o644
    assert host.service("osism.target").is_enabled
    assert (
        "OSISM target allowing to start/stop all OSISM service at once"
        in f.content_string
    )


def test_apt_preference(host):
    f = host.file("/etc/apt/preferences.d/docker-compose")
    assert not f.exists


def test_pkg(host):
    # We do NOT want the compose package
    package_name = get_variable(host, "docker_compose_package_name")
    assert package_name != ""

    package = host.package(package_name)
    assert not package.is_installed

    # We want to have the plugin package
    package_name = get_variable(host, "docker_compose_plugin_package_name")
    assert package_name != ""

    package = host.package(package_name)
    assert package.is_installed


def test_wrapper_file(host):
    f = host.file("/usr/local/bin/docker-compose")

    if not f.exists:
        pytest.skip("Wrapper file does not exist.")

    assert f.exists
    assert f.is_file
    assert f.mode == 0o755
    assert f.content_string.strip() == """#!/usr/bin/env bash

# The docker-compose CLI has been removed in OSISM.
# The Compose plugin for Docker is now used.
# The plugin can be called via 'docker compose'.

/usr/bin/docker compose "$@"
""".strip()


def test_docker_compose_installation(host):
    docker_compose_version = host.run("docker compose --version")
    assert docker_compose_version.rc == 0
    assert "compose version" in docker_compose_version.stdout.lower()

    # Note: On CentOS, sudo is typically required for Docker commands due to SELinux.

    # Run a deployment
    with host.sudo():
        deployment = host.run(
            "docker compose -f /tmp/docker_compose_test/compose.yaml up"
        )
    assert deployment.rc == 0
    assert "Hello from Docker!" in deployment.stdout
