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


"""Test utils.nrf53."""

import logging
import os

import mock
import pytest
from intelhex import IntelHex
from testfixtures import LogCapture

from gateway_code.open_nodes.node_nrf5340dk import NodeNrf5340Dk

from .. import nrf53

NET_FLASH = nrf53.NET_BASE


@pytest.fixture(name="log")
def fixture_log():
    """Capture the gateway_code logs."""
    log = LogCapture("gateway_code", level=logging.DEBUG)
    yield log
    log.uninstall()


@pytest.fixture(name="call")
def fixture_call():
    """Mock the OpenOCD process, keep its command"""
    with mock.patch("gateway_code.utils.subprocess_timeout.call") as call:
        call.return_value = 0
        yield call


def write_bin(tmp_path, data):
    """Write a binary firmware."""
    path = tmp_path / "firmware.bin"
    path.write_bytes(data)
    return str(path)


def ihex_with(*chunks):
    """Memory image with the (address, data) chunks"""
    ihex = IntelHex()
    for address, data in chunks:
        ihex.puts(address, data)
    return ihex


def openocd_cmd(call):
    """Command line of the last OpenOCD call"""
    return " ".join(call.call_args[1]["args"])


def test_split_cores():
    """Data below the network core flash goes to the application core."""
    app, net = nrf53.split_cores(ihex_with((0x0, b"app"), (nrf53.APP_UICR, b"uicr")))
    assert net is None
    assert app.segments() == [(0x0, 0x3), (nrf53.APP_UICR, nrf53.APP_UICR + 4)]

    app, net = nrf53.split_cores(ihex_with((NET_FLASH, b"net"), (nrf53.NET_UICR, b"uicr")))
    assert app is None
    assert net.segments() == [(NET_FLASH, NET_FLASH + 3), (nrf53.NET_UICR, nrf53.NET_UICR + 4)]

    app, net = nrf53.split_cores(ihex_with((0x0, b"app"), (NET_FLASH, b"net")))
    assert app.tobinstr(start=0x0, size=3) == b"app"
    assert net.tobinstr(start=NET_FLASH, size=3) == b"net"

    assert nrf53.split_cores(IntelHex()) == (None, None)


@pytest.mark.parametrize(
    "chunk",
    [
        (0x20000000, b"ram"),
        (0x02000000, b"out"),
        (0x00100000 - 2, b"end"),
        (0x00200000, b"gap"),
        (NET_FLASH - 2, b"across"),
        (NET_FLASH + 0x40000, b"end"),
        (nrf53.NET_UICR + 0x380, b"end"),
    ],
)
def test_split_cores_invalid(chunk):
    """Data outside the flash and UICR of the cores is refused."""
    with pytest.raises(ValueError):
        nrf53.split_cores(ihex_with(chunk))


def test_writes_uicr():
    """Data in the UICR of either core is detected."""
    assert not nrf53.writes_uicr(ihex_with((0x0, b"app"), (NET_FLASH, b"net")))
    assert nrf53.writes_uicr(ihex_with((0x0, b"app"), (nrf53.APP_UICR + 0x100, b"u")))
    assert nrf53.writes_uicr(ihex_with((nrf53.NET_UICR, b"uicr")))


@pytest.mark.parametrize("name", list(nrf53.PROTECT_REGISTERS))
@pytest.mark.parametrize("value", [0x00000000, 0x12345678])
def test_enabled_protect_registers(name, value):
    """Values other than the unprotected ones enable the protections."""
    address = nrf53.PROTECT_REGISTERS[name][0]
    ihex = ihex_with((address, value.to_bytes(4, "little")))
    assert nrf53.nrf52.enabled_protect_registers(ihex, nrf53.PROTECT_REGISTERS) == [name]


@pytest.mark.parametrize(
    "address",
    [nrf53.APP_UICR_APPROTECT, nrf53.APP_UICR_SECUREAPPROTECT, nrf53.NET_UICR_APPROTECT],
)
def test_unprotected_access_ports(address):
    """Unprotected is accepted in the access port protections."""
    ihex = ihex_with((address, nrf53.UNPROTECTED.to_bytes(4, "little")))
    assert not nrf53.nrf52.enabled_protect_registers(ihex, nrf53.PROTECT_REGISTERS)


def test_check_firmware(tmp_path, log):
    """Firmwares locking the node or outside the cores are refused."""
    assert nrf53.check_firmware(NodeNrf5340Dk.FW_IDLE)
    assert nrf53.check_firmware(NodeNrf5340Dk.FW_AUTOTEST)
    log.check()

    protected = write_bin(tmp_path, bytes(4))
    assert nrf53.check_firmware(protected, binary=True, address=NET_FLASH)
    assert not nrf53.check_firmware(protected, binary=True, address=nrf53.NET_UICR_ERASEPROTECT)
    assert not nrf53.check_firmware(protected, binary=True, address=0x20000000)
    log.check(
        (
            "gateway_code",
            "ERROR",
            "Firmware enables the nRF5340 UICR network core ERASEPROTECT protection, "
            "refused: it would lock the node",
        ),
        (
            "gateway_code",
            "ERROR",
            "Invalid firmware: Data outside the nRF5340 flash and UICR: 0x20000000-0x20000004",
        ),
    )


def test_flash_cmd():
    """Each core is written through its target, then unprotected."""
    cmd = nrf53.OpenOCDNrf53.flash_cmd("app.hex", "net.hex")
    assert cmd.startswith(' -c "iotlab_nrf53_unlock 1" -c "reset init"')
    assert (
        ' -c "targets nrf53.cpunet"'
        ' -c "flash write_image erase net.hex"'
        ' -c "verify_image net.hex"'
        ' -c "flash fillw 0x01FF8000 0x50FA50FA 1"'
    ) in cmd
    assert cmd.endswith(' -c "targets nrf53.cpuapp" -c "reset run" -c "shutdown"')

    cmd = nrf53.OpenOCDNrf53.flash_cmd(None, "net.hex")
    assert "app.hex" not in cmd
    assert "0x00FF8000" not in cmd

    cmd = nrf53.OpenOCDNrf53.flash_cmd("app.hex", None, erase_all=True)
    assert cmd.startswith(' -c "nrf53_recover" -c "poll on" -c "reset init"')
    assert "iotlab_nrf53_unlock" not in cmd


def test_openocd_flash(tmp_path, call):
    """The firmware is split in one Intel hex file per core."""
    ocd = nrf53.OpenOCDNrf53.from_node(NodeNrf5340Dk)
    images = {}

    def _read_images(**kwargs):
        for name in ("app.hex", "net.hex"):
            path = [arg for arg in kwargs["args"] if arg.endswith(name)]
            images[name] = IntelHex(path[0].split()[-1]) if path else None
        return 0

    call.side_effect = _read_images
    firmware = write_bin(tmp_path, b"net")
    assert ocd.flash(firmware, binary=True, offset=NET_FLASH) == 0
    assert images["app.hex"] is None
    assert images["net.hex"].tobinstr(start=NET_FLASH, size=3) == b"net"
    assert "iotlab_nrf53_unlock 1" in openocd_cmd(call)

    assert ocd.flash(NodeNrf5340Dk.FW_IDLE) == 0
    assert images["net.hex"] is None
    assert images["app.hex"].minaddr() == 0x0
    assert "iotlab_nrf53_unlock 0" in openocd_cmd(call)

    uicr = write_bin(tmp_path, nrf53.UNPROTECTED.to_bytes(4, "little"))
    assert ocd.flash(uicr, binary=True, offset=nrf53.APP_UICR_APPROTECT) == 0
    assert "nrf53_recover" in openocd_cmd(call)

    # temporary files removed
    assert not any(
        os.path.exists(arg.split()[-1]) for arg in call.call_args[1]["args"] if ".hex" in arg
    )

    call.side_effect = None
    call.return_value = 42
    assert ocd.flash(NodeNrf5340Dk.FW_IDLE) == 42


def test_openocd_flash_invalid(tmp_path, call):
    """Invalid firmwares are not flashed."""
    ocd = nrf53.OpenOCDNrf53.from_node(NodeNrf5340Dk)
    assert ocd.flash(write_bin(tmp_path, b"ram"), binary=True, offset=0x20000000) == 1
    assert ocd.flash(str(tmp_path / "missing.elf")) == 1
    call.assert_not_called()


def test_openocd_reset_erase(call):
    """Reset through the CTRL-AP, erase both cores with nrf53_recover."""
    ocd = nrf53.OpenOCDNrf53.from_node(NodeNrf5340Dk)
    assert ocd.reset() == 0
    assert openocd_cmd(call).endswith("-c iotlab_nrf53_reset -c shutdown")
    assert ocd.erase_all() == 0
    assert openocd_cmd(call).endswith("-c nrf53_recover -c shutdown")


@mock.patch("gateway_code.common.wait_tty", mock.Mock(return_value=0))
@mock.patch.object(NodeNrf5340Dk, "clear_serial", mock.Mock(return_value=0))
def test_node_flash(tmp_path):
    """The idle firmware is flashed after erasing both cores."""
    node = NodeNrf5340Dk.__new__(NodeNrf5340Dk)
    node.openocd = mock.Mock()
    node.openocd.erase_all.return_value = 0
    node.openocd.flash.return_value = 0

    assert node.flash(None) == 0
    node.openocd.erase_all.assert_called_once()
    node.openocd.flash.assert_called_with(NodeNrf5340Dk.FW_IDLE, False, 0)

    node.openocd.reset_mock()
    firmware = write_bin(tmp_path, b"net")
    assert node.flash(firmware, binary=True, offset=NET_FLASH) == 0
    node.openocd.erase_all.assert_not_called()
    node.openocd.flash.assert_called_with(firmware, True, NET_FLASH)

    node.openocd.reset_mock()
    node.openocd.erase_all.return_value = 1
    assert node.flash(None) == 1
    node.openocd.flash.assert_not_called()

    protected = write_bin(tmp_path, bytes(4))
    assert node.flash(protected, binary=True, offset=nrf53.APP_UICR_APPROTECT) == 1
    node.openocd.flash.assert_not_called()
