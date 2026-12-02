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

"""gateway_code.open_nodes.node_lopy unit tests files"""

import mock
from mock import patch

from gateway_code.open_nodes.node_lopy import NodeLopy
from gateway_code.utils import subprocess_timeout


def _patches():
    """Waits, sleeps, serial redirection, esptool, GPIO line and updater"""
    return [
        patch("gateway_code.common.wait_tty", return_value=0),
        patch("gateway_code.common.wait_no_tty", return_value=0),
        patch("time.sleep"),
        patch("gateway_code.utils.serial_redirection.SerialRedirection.start", return_value=0),
        patch("gateway_code.utils.serial_redirection.SerialRedirection.stop", return_value=0),
        patch("gateway_code.utils.esp.Esp.flash", return_value=0),
        patch("gateway_code.utils.gpio_line.pulse", return_value=0),
        patch("gateway_code.utils.subprocess_timeout.call", return_value=0),
    ]


def _start():
    """Start the patches, return the mocks by name"""
    mocks = [p.start() for p in _patches()]
    names = ["wait_tty", "wait_no_tty", "sleep", "start", "stop", "flash", "pulse", "call"]
    return dict(zip(names, mocks))


def teardown_function():
    """Stop the patches of _start"""
    patch.stopall()


def test_setup_teardown():
    """Setup flashes the firmware, teardown the idle one (binary)"""
    mocks = _start()
    node = NodeLopy()
    assert node.programmer is node.esp
    assert node.status() == 0

    assert node.setup("fw.bin") == 0
    mocks["flash"].assert_called_with("fw.bin", False, 0)
    # download mode enabled then disabled, each between two resets
    assert mocks["pulse"].call_count == 4
    updater = [c.kwargs["args"] for c in mocks["call"].call_args_list]
    assert updater[0][-2:] == ["--pic", "-x"]
    assert updater[1][-1] == "--pic"
    mocks["start"].assert_called_once()
    mocks["stop"].assert_not_called()

    assert node.teardown() == 0
    mocks["flash"].assert_called_with(NodeLopy.FW_IDLE, True, 0)
    mocks["stop"].assert_called_once()


def test_flash_reset():
    """Flash stops and restarts the serial redirection, reset pulses GPIO4"""
    mocks = _start()
    node = NodeLopy()
    assert node.flash("fw.bin", binary=True, offset=0x1000) == 0
    mocks["flash"].assert_called_with("fw.bin", True, 0x1000)
    mocks["stop"].assert_called_once()
    mocks["start"].assert_called_once()

    mocks["pulse"].reset_mock()
    assert node.reset() == 0
    mocks["pulse"].assert_called_once_with("GPIO4")


def test_updater_timeout():
    """A timeout of the pycom updater is an error"""
    mocks = _start()
    mocks["call"].side_effect = subprocess_timeout.TimeoutExpired(mock.Mock("updater"), "timeout")
    node = NodeLopy()
    assert node._call_cmd("-x") == 1  # pylint:disable=protected-access
