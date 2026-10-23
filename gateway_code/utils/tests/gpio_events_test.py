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


"""Test utils.gpio_events, with a fake libgpiod module"""

# pylint: disable=missing-docstring,protected-access,too-few-public-methods
# fake gpiod module: members set at runtime
# pylint: disable=no-member

import json
import socket
import sys
import time
import types

import mock

from gateway_code.utils.gpio_events import GpioEvents, event_line


def test_event_line():
    assert json.loads(event_line("trigger", 1, 1712345678000042999)) == {
        "timestamp_s": 1712345678,
        "timestamp_us": 42,
        "value": 1,
        "name": "trigger",
    }
    assert event_line("trigger", 0, 1712345678000042999, stream_key=True) == (
        '{"stream":"event","time":"1712345678.000042","value":0,"name":"trigger"}\n'
    )


class FakeEdgeEvent:
    class Type:
        RISING_EDGE = "rising"
        FALLING_EDGE = "falling"

    def __init__(self, line_offset, event_type, timestamp_ns):
        self.line_offset = line_offset
        self.event_type = event_type
        self.timestamp_ns = timestamp_ns


class FakeRequest:
    def __init__(self, events):
        self.events = list(events)
        self.released = False

    def wait_edge_events(self, timeout):
        if self.events:
            return True
        time.sleep(timeout)
        return False

    def read_edge_events(self):
        events, self.events = self.events, []
        return events

    def release(self):
        self.released = True


def fake_gpiod(request):
    gpiod = types.ModuleType("gpiod")
    gpiod.LineSettings = mock.Mock()
    gpiod.request_lines = mock.Mock(return_value=request)
    gpiod.Chip = mock.Mock()
    gpiod.Chip.return_value.line_offset_from_id.return_value = 17
    line = types.ModuleType("gpiod.line")
    line.Clock = mock.Mock()
    line.Edge = mock.Mock()
    gpiod.line = line
    return {"gpiod": gpiod, "gpiod.line": line}


def test_events(tmp_path):
    request = FakeRequest(
        [
            FakeEdgeEvent(17, FakeEdgeEvent.Type.RISING_EDGE, 15000042000),
            FakeEdgeEvent(4, FakeEdgeEvent.Type.FALLING_EDGE, 15000043000),
        ]
    )
    modules = fake_gpiod(request)
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    socket_addr = f"127.0.0.1:{server.getsockname()[1]}"
    jsonl_path = str(tmp_path / "event.jsonl")

    lines = [{"name": "trigger", "line": "GPIO17"}, {"name": "ack", "line": 4}]
    with mock.patch.dict(sys.modules, modules):
        events = GpioEvents(lines, jsonl_path, socket_addr)
        assert events.start() == 0
        client, _ = server.accept()
        client.settimeout(5)
        received = b""
        while received.count(b"\n") < 2:
            received += client.recv(512)
        assert events.stop() == 0

    assert request.released
    modules["gpiod"].request_lines.assert_called_once()
    assert modules["gpiod"].request_lines.call_args[0][0] == "/dev/gpiochip0"
    assert received.decode().splitlines() == [
        '{"stream":"event","time":"15.000042","value":1,"name":"trigger"}',
        '{"stream":"event","time":"15.000043","value":0,"name":"ack"}',
    ]
    with open(jsonl_path) as _file:
        assert [json.loads(line)["name"] for line in _file] == ["trigger", "ack"]
    client.close()
    server.close()


def test_start_errors():
    # no libgpiod
    with mock.patch.dict(sys.modules, {"gpiod": None}):
        assert GpioEvents([{"name": "a", "line": 1}]).start() == 1

    # line request error
    modules = fake_gpiod(FakeRequest([]))
    modules["gpiod"].request_lines.side_effect = OSError("busy")
    with mock.patch.dict(sys.modules, modules):
        assert GpioEvents([{"name": "a", "line": 1}]).start() == 1


def test_send_errors():
    events = GpioEvents([], socket_addr="127.0.0.1:1")
    # nobody listening: dropped
    events._send('{"a":1}\n')
    assert events._sock is None
