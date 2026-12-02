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


"""Output lines of the gateway GPIOs (libgpiod), e.g. the reset of an open
node wired to a Raspberry Pi GPIO

A line is found by its name ("GPIO17" on every Raspberry Pi) on all the GPIO
chips: its chip and offset differ between the models and kernels.
"""

import glob
import logging
import time

LOGGER = logging.getLogger("gateway_code")

CONSUMER = "iotlab-gateway"


def find_line(name):
    """(chip path, line offset) of the line named `name`, None if no chip has
    it; libgpiod must be importable (pulse checks it)"""
    import gpiod  # pylint:disable=import-outside-toplevel,import-error

    for path in sorted(glob.glob("/dev/gpiochip*")):
        try:
            with gpiod.Chip(path) as chip:
                return path, chip.line_offset_from_id(name)
        except (OSError, ValueError):
            continue
    return None


def pulse(name, duration=0.2):
    """Set the line named `name` high for `duration` seconds, low before and
    after; the line is released afterwards. Returns 0 on success."""
    try:
        import gpiod  # pylint:disable=import-outside-toplevel
        from gpiod.line import Direction, Value  # pylint:disable=import-outside-toplevel
    except ImportError:
        LOGGER.error("GPIO %s: libgpiod python module not available", name)
        return 1

    found = find_line(name)
    if found is None:
        LOGGER.error("GPIO %s: no such line on this gateway", name)
        return 1
    path, offset = found
    settings = gpiod.LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)
    try:
        with gpiod.request_lines(path, consumer=CONSUMER, config={offset: settings}) as request:
            time.sleep(duration)
            request.set_value(offset, Value.ACTIVE)
            time.sleep(duration)
            request.set_value(offset, Value.INACTIVE)
            time.sleep(duration)
    except (OSError, ValueError) as err:
        LOGGER.error("GPIO %s: %s", name, err)
        return 1
    return 0
