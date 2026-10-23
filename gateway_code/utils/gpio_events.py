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


"""Events of the GPIO lines between the gateway and the open node

For open nodes wired to the GPIOs of the gateway (USB boards on Raspberry
Pi gateways). The edges are read with libgpiod (kernel timestamps, real time
clock) and written as the control_node_serial events:

  - JSON lines file of the event stream
  - streaming socket (JSON lines with "stream" and "time" keys)

value: line level after the edge, name: the line name in conf/gpios.
"""

import json
import logging
import socket
import threading

LOGGER = logging.getLogger("gateway_code")

DEFAULT_CHIP = "/dev/gpiochip0"


def event_line(name, value, timestamp_ns, stream_key=False):
    """JSON line of an event"""
    seconds, nanoseconds = divmod(int(timestamp_ns), 1000000000)
    microseconds = nanoseconds // 1000
    if stream_key:
        event = {"stream": "event", "time": f"{seconds}.{microseconds:06d}"}
    else:
        event = {"timestamp_s": seconds, "timestamp_us": microseconds}
    event["value"] = int(value)
    event["name"] = name
    return json.dumps(event, separators=(",", ":")) + "\n"


class GpioEvents:  # pylint:disable=too-many-instance-attributes
    """Read the edges of gateway GPIO lines in a thread

    :param lines: conf/gpios entries ({"name", "line", "chip"}), "line" is a
                  line offset or a line name of "chip" (/dev/gpiochip0)
    :param jsonl_path: event JSON lines file, None for none
    :param socket_addr: streaming socket "host:port", None for none
    """

    POLL_TIMEOUT_S = 0.5

    def __init__(self, lines, jsonl_path=None, socket_addr=None):
        self.lines = lines
        self.jsonl_path = jsonl_path
        self.socket_addr = socket_addr
        self._requests = []
        self._names = {}
        self._file = None
        self._sock = None
        self._run = threading.Event()
        self._thread = None

    def start(self):
        """Request the lines and start reading their edges"""
        try:
            import gpiod  # pylint:disable=import-outside-toplevel
            from gpiod.line import Clock, Edge  # pylint:disable=import-outside-toplevel
        except ImportError:
            LOGGER.error("GPIO events: libgpiod python module not available")
            return 1

        try:
            by_chip = {}
            for line in self.lines:
                by_chip.setdefault(line.get("chip", DEFAULT_CHIP), []).append(line)
            for chip, chip_lines in by_chip.items():
                settings = gpiod.LineSettings(edge_detection=Edge.BOTH, event_clock=Clock.REALTIME)
                request = gpiod.request_lines(
                    chip,
                    consumer="iotlab-gpio-events",
                    config={tuple(line["line"] for line in chip_lines): settings},
                )
                self._requests.append(request)
                for line in chip_lines:
                    offset = (
                        line["line"]
                        if isinstance(line["line"], int)
                        else gpiod.Chip(chip).line_offset_from_id(line["line"])
                    )
                    self._names[(id(request), offset)] = line["name"]
            if self.jsonl_path is not None:
                self._file = open(self.jsonl_path, "a")
        except (OSError, ValueError) as err:
            LOGGER.error("GPIO events: %s", err)
            self.stop()
            return 1

        self._run.set()
        self._thread = threading.Thread(target=self._read_events, daemon=True)
        self._thread.start()
        return 0

    def stop(self):
        """Stop reading, release the lines"""
        self._run.clear()
        if self._thread is not None:
            self._thread.join()
            self._thread = None
        for request in self._requests:
            request.release()
        self._requests = []
        self._names = {}
        if self._file is not None:
            self._file.close()
            self._file = None
        self._socket_close()
        return 0

    def _read_events(self):
        while self._run.is_set():
            for request in self._requests:
                if not request.wait_edge_events(self.POLL_TIMEOUT_S / len(self._requests)):
                    continue
                for event in request.read_edge_events():
                    name = self._names.get((id(request), event.line_offset), "")
                    value = 1 if event.event_type == event.Type.RISING_EDGE else 0
                    self._output(name, value, event.timestamp_ns)

    def _output(self, name, value, timestamp_ns):
        if self._file is not None:
            self._file.write(event_line(name, value, timestamp_ns))
            self._file.flush()
        if self.socket_addr is not None:
            self._send(event_line(name, value, timestamp_ns, stream_key=True))

    def _send(self, line):
        """Best effort, as control_node_serial: dropped on error"""
        try:
            if self._sock is None:
                host, port = self.socket_addr.rsplit(":", 1)
                self._sock = socket.create_connection((host, int(port)), timeout=1)
            self._sock.sendall(line.encode())
        except OSError:
            self._socket_close()

    def _socket_close(self):
        if self._sock is not None:
            self._sock.close()
            self._sock = None
