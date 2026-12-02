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

"""Test utils.esp: esptool command lines"""

import mock
from mock import patch

from gateway_code.utils import subprocess_timeout
from gateway_code.utils.esp import OFFSET, Esp

CONF = {"tty": "/dev/ttyON_ESP", "baudrate": 921600, "chip": "esp32-c6"}


@patch("gateway_code.utils.subprocess_timeout.call")
def test_flash(call, tmp_path):
    """esptool.py write_flash, at the offset of a binary, OFFSET otherwise"""
    firmware = tmp_path / "fw.bin"
    firmware.write_bytes(b"\xe9")
    call.return_value = 0
    esp = Esp(CONF)

    assert esp.flash(str(firmware), binary=True, offset=0x10000) == 0
    args = call.call_args.kwargs["args"]
    assert args[:7] == [
        "esptool.py",
        "--chip",
        "esp32-c6",
        "--port",
        "/dev/ttyON_ESP",
        "--baud",
        "921600",
    ]
    assert "write_flash" in args
    assert args[-2:] == ["0x10000", str(firmware)]
    assert call.call_args.kwargs["stdout"] is esp.DEVNULL

    assert esp.flash(str(firmware), binary=False) == 0
    assert call.call_args.kwargs["args"][-2:] == [OFFSET, str(firmware)]


@patch("gateway_code.utils.subprocess_timeout.call")
def test_flash_errors(call, tmp_path):
    """Missing firmware, esptool timeout"""
    esp = Esp(CONF, verb=True)
    assert esp.out is None
    assert esp.flash(str(tmp_path / "missing.bin")) == 1
    call.assert_not_called()

    firmware = tmp_path / "fw.bin"
    firmware.write_bytes(b"\xe9")
    call.side_effect = subprocess_timeout.TimeoutExpired(mock.Mock("esptool"), "timeout")
    assert esp.flash(str(firmware)) == 1
