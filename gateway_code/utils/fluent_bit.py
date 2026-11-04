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


"""Fluent Bit process streaming the measures of an experiment

control_node_serial sends the measures as JSON lines on a localhost TCP
socket. Fluent Bit sets their record time ("time" key), labels them (site,
node, archi, exp_id, user) and sends them to the ingest proxy, with the
experiment token, as InfluxDB line protocol: one measurement per stream.

The buffer is in RAM (tmpfs) with a size limit: the files of the experiment
are the complete record, the streamed data can be dropped on long outages.
"""

import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

from .external_process import ExternalProcess

LOGGER = logging.getLogger("gateway_code")

LOG_DIR = "/var/log/gateway-server"
FLUENT_BIT_LOG_FILE = os.path.join(LOG_DIR, "fluent_bit.log")


def _label_value(value):
    """Label value usable in the Fluent Bit configuration (no spaces)"""
    return re.sub(r"[^A-Za-z0-9_.:-]", "_", str(value))


class FluentBit(ExternalProcess):  # pylint:disable=too-many-instance-attributes
    """Fluent Bit process of an experiment

    :param url: ingest proxy base URL (http[s]://host[:port][/prefix])
    :param token: experiment token
    :param exp_id: experiment id
    :param labels: labels added to each measure, dict
    :param streaming: streaming configuration of the profile: the streamed
                      measures, the destinations passed to the ingest proxy
    """

    NAME = "fluent_bit"
    PATH = "/usr/local/bin/fluent-bit"
    LISTEN_HOST = "127.0.0.1"
    LISTEN_PORT = 5170
    # tmpfs: the root filesystem of the gateways is read only
    BUFFER_ROOT = "/run/iotlab-fluent-bit"
    BUFFER_SIZE = "64M"
    # Shutdown: Grace seconds to flush, then the process is stopped
    GRACE_S = 2
    STOP_TIMEOUT_S = 5
    # start: wait for the input socket
    LISTEN_TIMEOUT_S = 10

    # net.dns.resolver LEGACY: getaddrinfo. The default resolver (c-ares)
    # fails on the gateways, /etc/resolv.conf is a link to /proc/net/pnp
    CONFIG = """\
[SERVICE]
    Flush                     1
    Grace                     {grace}
    Daemon                    off
    Log_Level                 warn
    Parsers_File              {parsers_file}
    storage.path              {buffer_dir}
    storage.sync              normal
    storage.max_chunks_up     16

[INPUT]
    Name                      tcp
    Listen                    {listen_host}
    Port                      {listen_port}
    Format                    none
    Tag                       measures
    storage.type              filesystem

[FILTER]
    Name                      parser
    Match                     measures
    Key_Name                  log
    Parser                    iotlab_measures

[FILTER]
    Name                      rewrite_tag
    Match                     measures
    Rule                      $stream ^({streams})$ $1 false

[FILTER]
    Name                      modify
    Match_Regex               ^({streams})$
    Remove                    stream
{labels}
[OUTPUT]
    Name                      influxdb
    Match_Regex               ^({streams})$
    Host                      {host}
    Port                      {port}
    URI                       {uri}
    HTTP_Token                {token}
    Tag_Keys                  {tag_keys}
    Sequence_Tag              off
    tls                       {tls}
    tls.verify                {tls}
    Retry_Limit               no_limits
    net.dns.resolver          LEGACY
    storage.total_limit_size  {buffer_size}
"""

    PARSERS = """\
[PARSER]
    Name                      iotlab_measures
    Format                    json
    Time_Key                  time
    Time_Format               %s.%L
    Time_Keep                 off
"""

    def __init__(self, url, token, exp_id, labels, streaming):
        self.url = url
        self.token = token
        self.exp_id = exp_id
        self.labels = labels
        self.streams = streaming.streams
        # names checked by the profile: letters, digits, "_", "-"
        self.destinations = streaming.destinations
        self.config_dir = None
        self.buffer_dir = None
        self.process_cmd = None
        self.stdout = self._log_file()
        super().__init__()

    @staticmethod
    def _log_file():
        try:
            return open(FLUENT_BIT_LOG_FILE, "a")
        except OSError:
            return None  # devnull

    @property
    def socket_addr(self):
        """Address of the measures socket, for control_node_serial"""
        return f"{self.LISTEN_HOST}:{self.LISTEN_PORT}"

    def config(self, parsers_file, buffer_dir):
        """Fluent Bit configuration

        :raises ValueError: on an invalid url
        """
        url = urlsplit(self.url)
        if url.scheme not in ("http", "https") or not url.hostname:
            raise ValueError(f"Invalid streaming url: {self.url}")
        tls = url.scheme == "https"
        port = url.port or (443 if tls else 80)
        prefix = url.path.rstrip("/")

        labels = "".join(
            f"    Add                       {key} {_label_value(value)}\n"
            for key, value in self.labels.items()
        )
        # event name: label too
        tag_keys = " ".join(list(self.labels) + ["name"])

        return self.CONFIG.format(
            grace=self.GRACE_S,
            parsers_file=parsers_file,
            buffer_dir=buffer_dir,
            listen_host=self.LISTEN_HOST,
            listen_port=self.LISTEN_PORT,
            streams="|".join(self.streams),
            labels=labels,
            host=url.hostname,
            port=port,
            uri=(
                f"{prefix}/insert/{self.exp_id}/influx/write"
                f"?destinations={','.join(self.destinations)}"
            ),
            token=self.token,
            tag_keys=tag_keys,
            tls="on" if tls else "off",
            buffer_size=self.BUFFER_SIZE,
        )

    def start(self):
        """Write the configuration and start Fluent Bit

        Return 0 when Fluent Bit listens on its measures socket.
        """
        try:
            os.makedirs(self.BUFFER_ROOT, exist_ok=True)
            self.buffer_dir = tempfile.mkdtemp(prefix=f"{self.exp_id}_", dir=self.BUFFER_ROOT)
            # the configuration has the token: private directory and files
            self.config_dir = tempfile.mkdtemp(prefix="fluent-bit_")
            parsers_file = os.path.join(self.config_dir, "parsers.conf")
            config_file = os.path.join(self.config_dir, "fluent-bit.conf")
            self._write(parsers_file, self.PARSERS)
            self._write(config_file, self.config(parsers_file, self.buffer_dir))
        except (OSError, ValueError) as err:
            LOGGER.error("Fluent Bit configuration error: %s", err)
            self._cleanup()
            return 1

        self.process_cmd = [self.PATH, "-c", config_file]
        if super().start():
            LOGGER.error("Fluent Bit start error")
            self.stop()
            return 1
        if not self._wait_listen():
            LOGGER.error("Fluent Bit doesn't listen on %s", self.socket_addr)
            self.stop()
            return 1
        return 0

    @staticmethod
    def _write(path, content):
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as _file:
            _file.write(content)

    def _wait_listen(self):
        end = time.monotonic() + self.LISTEN_TIMEOUT_S
        while time.monotonic() < end:
            try:
                with socket.create_connection((self.LISTEN_HOST, self.LISTEN_PORT), timeout=1):
                    return True
            except OSError:
                time.sleep(0.2)
        return False

    def stop(self):
        """Stop Fluent Bit: one SIGTERM and Grace seconds to flush"""
        self._run = False
        process = self.process
        if process is not None:
            try:
                process.send_signal(signal.SIGTERM)
                process.wait(timeout=self.STOP_TIMEOUT_S)
            except OSError:
                pass  # already terminated
            except subprocess.TimeoutExpired:
                LOGGER.warning("Fluent Bit not stopped in %ds", self.STOP_TIMEOUT_S)
        # kill if still running, thread cleanup
        if self.is_alive():
            super().stop()
        self._cleanup()
        return 0

    def check_error(self, retcode):
        """Log unexpected terminations, it is restarted"""
        if retcode and self._run:
            LOGGER.warning("%s error or restarted: %d", self.NAME, retcode)
        return retcode

    def _cleanup(self):
        for path in (self.config_dir, self.buffer_dir):
            if path is not None:
                shutil.rmtree(path, ignore_errors=True)
        self.config_dir = None
        self.buffer_dir = None
