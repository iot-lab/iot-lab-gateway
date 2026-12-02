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


"""Test utils.gpio_line, with a fake libgpiod module"""

# pylint: disable=missing-docstring
# fake gpiod module: members set at runtime
# pylint: disable=no-member

import sys
import types

import mock

from gateway_code.utils import gpio_line


def fake_gpiod(offsets):
    """gpiod module whose chips have the lines `offsets`: {path: {name: offset}}"""
    gpiod = types.ModuleType("gpiod")

    def chip(path):
        lines = offsets.get(path, {})
        ctx = mock.MagicMock()
        ctx.__enter__.return_value.line_offset_from_id.side_effect = lambda name: (
            lines[name] if name in lines else (_ for _ in ()).throw(OSError("no line"))
        )
        return ctx

    gpiod.Chip = mock.Mock(side_effect=chip)
    gpiod.LineSettings = mock.Mock()
    gpiod.request_lines = mock.MagicMock()
    line = types.ModuleType("gpiod.line")
    line.Direction = mock.Mock()
    line.Value = mock.Mock()
    gpiod.line = line
    return {"gpiod": gpiod, "gpiod.line": line}


@mock.patch("glob.glob", return_value=["/dev/gpiochip0", "/dev/gpiochip4"])
def test_find_line(_glob):
    modules = fake_gpiod({"/dev/gpiochip4": {"GPIO17": 17}})
    with mock.patch.dict(sys.modules, modules):
        assert gpio_line.find_line("GPIO17") == ("/dev/gpiochip4", 17)
        assert gpio_line.find_line("GPIO4") is None


@mock.patch("time.sleep")
@mock.patch("glob.glob", return_value=["/dev/gpiochip0"])
def test_pulse(_glob, _sleep):
    modules = fake_gpiod({"/dev/gpiochip0": {"GPIO17": 17}})
    gpiod, line = modules["gpiod"], modules["gpiod.line"]
    with mock.patch.dict(sys.modules, modules):
        assert gpio_line.pulse("GPIO17") == 0
    args, kwargs = gpiod.request_lines.call_args
    assert args == ("/dev/gpiochip0",)
    assert list(kwargs["config"]) == [17]
    request = gpiod.request_lines.return_value.__enter__.return_value
    assert request.set_value.call_args_list == [
        mock.call(17, line.Value.ACTIVE),
        mock.call(17, line.Value.INACTIVE),
    ]


@mock.patch("glob.glob", return_value=["/dev/gpiochip0"])
def test_pulse_errors(_glob):
    # no such line (an A8 gateway)
    with mock.patch.dict(sys.modules, fake_gpiod({})):
        assert gpio_line.pulse("GPIO17") == 1
    # the request fails (permissions)
    modules = fake_gpiod({"/dev/gpiochip0": {"GPIO17": 17}})
    modules["gpiod"].request_lines.side_effect = PermissionError("denied")
    with mock.patch.dict(sys.modules, modules):
        assert gpio_line.pulse("GPIO17") == 1
    # no libgpiod
    with mock.patch.dict(sys.modules, {"gpiod": None}):
        assert gpio_line.pulse("GPIO17") == 1
