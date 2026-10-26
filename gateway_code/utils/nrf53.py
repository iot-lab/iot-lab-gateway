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

"""Flash the nRF5340 application and network cores from a single firmware.

A firmware for the nRF5340 holds the application core image (flash at
0x00000000, UICR at 0x00FF8000) and/or the network core image (flash at
0x01000000, UICR at 0x01FF8000): it is split per core and each part is
written through its own core, as the network core memory is not reachable
from the application core.

The access port protection of the nRF5340 is enabled again at each pin
reset, unless the UICR APPROTECT register is Unprotected and the firmware
disables it at boot. The gateway writes Unprotected in the UICR of the
flashed cores, and recovers (erases) a locked device before flashing.

The UICR of the nRF5340 can't be erased alone, only with the whole device
(no NVMC ERASEUICR): a firmware writing the UICR is flashed after erasing
the whole device.
"""

import logging
import os
import tempfile
from typing import List, Optional, Tuple

from intelhex import IntelHex

from gateway_code import common
from gateway_code.utils import nrf52
from gateway_code.utils.openocd import OpenOCD

LOGGER = logging.getLogger("gateway_code")

NET_BASE = 0x01000000

APP_UICR = 0x00FF8000
NET_UICR = 0x01FF8000

APP_FLASH_REGION = (0x00000000, 0x00100000)
APP_UICR_REGION = (APP_UICR, APP_UICR + 0x1000)
NET_FLASH_REGION = (NET_BASE, NET_BASE + 0x40000)
NET_UICR_REGION = (NET_UICR, NET_UICR + 0x380)

REGIONS = (APP_FLASH_REGION, APP_UICR_REGION, NET_FLASH_REGION, NET_UICR_REGION)
UICR_REGIONS = (APP_UICR_REGION, NET_UICR_REGION)

ERASED_VALUE = 0xFFFFFFFF
UNPROTECTED = 0x50FA50FA

APP_UICR_APPROTECT = APP_UICR + 0x000
APP_UICR_SECUREAPPROTECT = APP_UICR + 0x01C
APP_UICR_ERASEPROTECT = APP_UICR + 0x020
NET_UICR_APPROTECT = NET_UICR + 0x000
NET_UICR_ERASEPROTECT = NET_UICR + 0x004

_ACCESS_OFF = (ERASED_VALUE, UNPROTECTED)
_ERASE_OFF = (ERASED_VALUE,)

# Any value but Unprotected enables the access port protections (the erased
# value included, they are written Unprotected by the gateway), any value but
# the erased one enables the erase protection.
PROTECT_REGISTERS: nrf52.ProtectRegisters = {
    "APPROTECT": (APP_UICR_APPROTECT, ERASED_VALUE, _ACCESS_OFF),
    "SECUREAPPROTECT": (APP_UICR_SECUREAPPROTECT, ERASED_VALUE, _ACCESS_OFF),
    "ERASEPROTECT": (APP_UICR_ERASEPROTECT, ERASED_VALUE, _ERASE_OFF),
    "network core APPROTECT": (NET_UICR_APPROTECT, ERASED_VALUE, _ACCESS_OFF),
    "network core ERASEPROTECT": (NET_UICR_ERASEPROTECT, ERASED_VALUE, _ERASE_OFF),
}

APP_UNPROTECT_REGISTERS = (APP_UICR_APPROTECT, APP_UICR_SECUREAPPROTECT)
NET_UNPROTECT_REGISTERS = (NET_UICR_APPROTECT,)


def split_cores(ihex: IntelHex) -> Tuple[Optional[IntelHex], Optional[IntelHex]]:
    """Application core and network core parts of a memory image.

    A core without data in the image gives None.

    :raises: ValueError if the image has data outside the flash and UICR of
             the cores.
    """
    app = IntelHex()
    net = IntelHex()
    for start, end in ihex.segments():
        if _region(start, end) is None:
            raise ValueError(f"Data outside the nRF5340 flash and UICR: 0x{start:08X}-0x{end:08X}")
        core = net if start >= NET_BASE else app
        core.puts(start, ihex.tobinstr(start=start, size=end - start))
    return (app if len(app) else None, net if len(net) else None)


def writes_uicr(ihex: IntelHex) -> bool:
    """Return True if the memory image has data in the UICR of a core"""
    return any(_region(start, end) in UICR_REGIONS for start, end in ihex.segments())


def _region(start: int, end: int) -> Optional[Tuple[int, int]]:
    """Flash or UICR region holding the [start, end) range, if any"""
    for region in REGIONS:
        if region[0] <= start and end <= region[1]:
            return region
    return None


def check_firmware(firmware_path: str, binary: bool = False, address: int = 0) -> bool:
    """Return False if the firmware can't be flashed or would lock the node.

    :param firmware_path: elf firmware, or binary firmware if `binary`
    :param binary: the firmware is a binary file
    :param address: flash address of a binary firmware
    """
    try:
        ihex = nrf52.firmware_to_ihex(firmware_path, binary, address)
        split_cores(ihex)
    except (OSError, ValueError) as err:
        LOGGER.error("Invalid firmware: %s", err)
        return False

    enabled = nrf52.enabled_protect_registers(ihex, PROTECT_REGISTERS)
    if enabled:
        LOGGER.error(
            "Firmware enables the nRF5340 UICR %s protection, refused: it would lock the node",
            " and ".join(enabled),
        )
        return False
    return True


class OpenOCDNrf53(OpenOCD):
    """OpenOCD for the nRF5340, flashing each core through its own target.

    Uses the target names of `target/nordic/nrf53.cfg` and the
    `iotlab_nrf53_unlock` and `iotlab_nrf53_reset` procedures of the node
    configuration file.
    """

    APP_TARGET = "nrf53.cpuapp"
    NET_TARGET = "nrf53.cpunet"

    # Through the CTRL-AP, the debug access may be locked
    RESET = ' -c "iotlab_nrf53_reset" -c "shutdown"'

    ERASE_ALL = ' -c "nrf53_recover" -c "shutdown"'

    def flash(self, fw_file, binary=False, offset=0):
        """Flash the application and/or network core parts of the firmware"""
        try:
            ihex = nrf52.firmware_to_ihex(common.abspath(fw_file), binary, offset)
            app, net = split_cores(ihex)
        except (OSError, ValueError) as err:
            LOGGER.error("%s", err)
            return 1

        with tempfile.TemporaryDirectory() as tmp_dir:
            app_file = self._write_hex(app, os.path.join(tmp_dir, "app.hex"))
            net_file = self._write_hex(net, os.path.join(tmp_dir, "net.hex"))
            return self._call_cmd(self.flash_cmd(app_file, net_file, writes_uicr(ihex)))

    def erase_all(self):
        """Erase the application and network cores, and their UICR"""
        return self._call_cmd(self.ERASE_ALL)

    @classmethod
    def flash_cmd(
        cls, app_file: Optional[str], net_file: Optional[str], erase_all: bool = False
    ) -> str:
        """OpenOCD commands flashing the given application and network files.

        The whole device is erased first with `erase_all`, else only if its
        debug access is locked. The network core is released by `reset
        init`. The UICR access port protections of the flashed cores are
        written Unprotected after the images.

        >>> print(OpenOCDNrf53.flash_cmd("app.hex", None).replace(' -c ', '\\n'))
        <BLANKLINE>
        "iotlab_nrf53_unlock 0"
        "reset init"
        "targets nrf53.cpuapp"
        "flash write_image erase app.hex"
        "verify_image app.hex"
        "flash fillw 0x00FF8000 0x50FA50FA 1"
        "flash fillw 0x00FF801C 0x50FA50FA 1"
        "targets nrf53.cpuapp"
        "reset run"
        "shutdown"
        """
        if erase_all:
            cmds = ["nrf53_recover", "poll on"]
        else:
            cmds = [f"iotlab_nrf53_unlock {int(net_file is not None)}"]
        cmds.append("reset init")
        for target, image, registers in (
            (cls.APP_TARGET, app_file, APP_UNPROTECT_REGISTERS),
            (cls.NET_TARGET, net_file, NET_UNPROTECT_REGISTERS),
        ):
            if image is None:
                continue
            cmds += [
                f"targets {target}",
                f"flash write_image erase {image}",
                f"verify_image {image}",
            ]
            cmds += _unprotect_cmds(registers)
        cmds += [f"targets {cls.APP_TARGET}", "reset run", "shutdown"]
        return "".join(f' -c "{cmd}"' for cmd in cmds)

    @staticmethod
    def _write_hex(ihex: Optional[IntelHex], path: str) -> Optional[str]:
        """Write `ihex` at `path`, return the path, or None without image"""
        if ihex is None:
            return None
        ihex.write_hex_file(path)
        return path


def _unprotect_cmds(registers: Tuple[int, ...]) -> List[str]:
    """OpenOCD commands writing Unprotected in the given UICR registers"""
    return [f"flash fillw 0x{address:08X} 0x{UNPROTECTED:08X} 1" for address in registers]
