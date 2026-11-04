# -*- coding:utf-8 -*-

# This file is a part of IoT-LAB gateway_code
# Copyright (C) 2015 INRIA (Contact: admin@iot-lab.info)
# Contributor(s) : see AUTHORS file
#
# This software is governed by the CeCILL license under French law
# and abiding by the rules of distribution of free software.  You can  use,
# modify and/ or redistribute the software under the terms of the CeCILL
# license as circulated by CEA, CNRS and INRIA at the following URL
# http://www.cecill.info.
#
# As a counterpart to the access to the source code and  rights to copy,
# modify and redistribute granted by the license, users are provided only
# with a limited warranty  and the software's author,  the holder of the
# economic rights,  and the successive licensors  have only  limited
# liability.
#
# The fact that you are presently reading this means that you have had
# knowledge of the CeCILL license and that you accept its terms.


"""Test utils.fluent_bit"""

# pylint: disable=missing-docstring,protected-access

import os
import stat
import subprocess

import mock
import pytest

from gateway_code.profile import Streaming
from gateway_code.utils import fluent_bit
from gateway_code.utils.fluent_bit import FluentBit

LABELS = {"site": "grenoble", "node": "m3-1", "archi": "m3", "exp_id": 123, "user": "us er"}


def new_fluent_bit(url="https://ingest.iot-lab.info:8443/prefix/", streams=None):
    streaming = Streaming(
        streams=streams or ["consumption", "event"], destinations=["iotlab", "mylab"]
    )
    return FluentBit(url, "secret-token", 123, LABELS, streaming)


def test_config():
    config = new_fluent_bit().config("/conf/parsers.conf", "/run/buffer")

    assert "Parsers_File              /conf/parsers.conf" in config
    assert "storage.path              /run/buffer" in config
    assert "Port                      5170" in config
    # only the streams of the profile
    assert "Rule                      $stream ^(consumption|event)$ $1 false" in config
    assert config.count("^(consumption|event)$") == 3
    # labels, values without spaces
    assert "Add                       site grenoble\n" in config
    assert "Add                       user us_er\n" in config
    assert "Tag_Keys                  site node archi exp_id user name" in config
    # no sequence tag: one series per point otherwise
    assert "Sequence_Tag              off" in config
    # ingest proxy
    assert "Host                      ingest.iot-lab.info" in config
    assert "Port                      8443" in config
    # the proxy forwards to the destinations of the profile
    assert (
        "URI                       /prefix/insert/123/influx/write?destinations=iotlab,mylab"
        in config
    )
    assert "HTTP_Token                secret-token" in config
    assert "tls                       on" in config
    assert "tls.verify                on" in config
    # the system resolver: /etc/resolv.conf is a link to /proc/net/pnp
    assert "net.dns.resolver          LEGACY" in config


def test_config_urls():
    config = new_fluent_bit("http://ingest").config("p", "b")
    assert "Port                      80\n" in config
    assert "URI                       /insert/123/influx/write?destinations=" in config
    assert "tls                       off" in config

    config = new_fluent_bit("https://ingest").config("p", "b")
    assert "Port                      443\n" in config

    for url in ("ftp://ingest", "ingest:8443", "https://"):
        with pytest.raises(ValueError):
            new_fluent_bit(url).config("p", "b")


@mock.patch.object(FluentBit, "BUFFER_ROOT", "/tmp/iotlab-fluent-bit-test")
@mock.patch("gateway_code.utils.external_process.ExternalProcess.start", return_value=0)
@mock.patch.object(FluentBit, "_wait_listen", return_value=True)
def test_start_stop(_wait_listen, _start):
    f_b = new_fluent_bit()
    assert f_b.start() == 0
    assert f_b.socket_addr == "127.0.0.1:5170"
    assert f_b.process_cmd[0] == FluentBit.PATH
    config_file = f_b.process_cmd[2]
    # private configuration: the token
    assert stat.S_IMODE(os.stat(config_file).st_mode) == 0o600
    with open(config_file) as _file:
        assert "secret-token" in _file.read()
    config_dir, buffer_dir = f_b.config_dir, f_b.buffer_dir
    assert os.path.isdir(buffer_dir)

    # stop: one SIGTERM, then the files are removed
    f_b.process = mock.Mock()
    assert f_b.stop() == 0
    f_b.process.send_signal.assert_called_once()
    f_b.process.wait.assert_called_with(timeout=FluentBit.STOP_TIMEOUT_S)
    assert not os.path.exists(config_dir)
    assert not os.path.exists(buffer_dir)


@mock.patch.object(FluentBit, "BUFFER_ROOT", "/tmp/iotlab-fluent-bit-test")
@mock.patch("gateway_code.utils.external_process.ExternalProcess.start", return_value=0)
def test_start_errors(_start):
    # invalid url: no process
    f_b = new_fluent_bit("ftp://ingest")
    assert f_b.start() == 1
    _start.assert_not_called()
    assert f_b.config_dir is None

    # not listening
    f_b = new_fluent_bit()
    with mock.patch.object(FluentBit, "_wait_listen", return_value=False):
        assert f_b.start() == 1
    assert f_b.config_dir is None

    # process start error
    _start.return_value = 1
    f_b = new_fluent_bit()
    assert f_b.start() == 1
    assert f_b.config_dir is None


def test_stop_timeout():
    f_b = new_fluent_bit()
    f_b.process = mock.Mock()
    f_b.process.wait.side_effect = subprocess.TimeoutExpired("fluent-bit", 5)
    f_b.process.send_signal.side_effect = None
    assert f_b.stop() == 0

    f_b.process = mock.Mock()
    f_b.process.send_signal.side_effect = OSError(3, "No such process")
    assert f_b.stop() == 0


def test_wait_listen():
    f_b = new_fluent_bit()
    with mock.patch("socket.create_connection") as create_connection:
        assert f_b._wait_listen()
        create_connection.assert_called_with(("127.0.0.1", 5170), timeout=1)

    with mock.patch.object(FluentBit, "LISTEN_TIMEOUT_S", 0.3):
        with mock.patch("socket.create_connection", side_effect=OSError()):
            with mock.patch("time.sleep"):
                assert not f_b._wait_listen()


def test_check_error():
    f_b = new_fluent_bit()
    f_b._run = True
    assert f_b.check_error(1) == 1
    assert f_b.check_error(0) == 0


def test_log_file():
    with mock.patch.object(fluent_bit, "FLUENT_BIT_LOG_FILE", "/non/existent/dir/log"):
        assert FluentBit._log_file() is None
