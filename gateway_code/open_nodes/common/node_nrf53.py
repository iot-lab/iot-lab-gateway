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


"""Common behavior of the open nodes based on a nRF5340 microcontroller"""

import logging

from gateway_code.config import static_path
from gateway_code.open_nodes.common.node_nrf52 import NodeNrf52Base
from gateway_code.utils import nrf53

LOGGER = logging.getLogger("gateway_code")


class NodeNrf53Base(NodeNrf52Base):
    # pylint: disable=too-few-public-methods,no-member
    """Mixin of the nRF5340 open nodes

    A firmware holds the application and/or network core images, flashed
    each through its core. Firmwares locking the debug access are refused.
    The idle firmware only covers the application core: both cores are
    erased before flashing it, so no firmware of a previous experiment stays
    on the network core.

    To put before the programmer base class: class Node(NodeNrf53Base, NodeJLinkBase)
    """

    OPENOCD_CLASS = nrf53.OpenOCDNrf53
    OPENOCD_CFG_FILE = static_path("iot-lab-nrf53.cfg")

    def check_firmware(self, firmware_path, binary=False, offset=0):
        """Return False if the firmware can't be flashed or would lock the node

        A binary firmware is flashed at ROM_START_ADDR + offset, as in `flash`.
        """
        if firmware_path is None:
            return True
        address = int(self.ROM_START_ADDR) + offset
        return nrf53.check_firmware(firmware_path, binary, address)

    def flash(self, firmware_path=None, binary=False, offset=0):
        """Flash the firmware, erase both cores before the idle firmware"""
        if firmware_path is None and self.openocd.erase_all() != 0:
            LOGGER.error("nRF5340 erase failed, not flashing the idle firmware")
            return 1
        return super().flash(firmware_path, binary, offset)
