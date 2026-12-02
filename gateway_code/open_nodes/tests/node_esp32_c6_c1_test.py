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

"""gateway_code.open_nodes.node_esp32_c6_c1 unit tests files"""

from mock import patch

from gateway_code.open_nodes.node_esp32_c6_c1 import NodeEsp32C6C1


def test_node_esp32_c6_c1_elf_target():
    """The ESP32-C6 is a RISC-V core, flashed with binary images only."""
    assert NodeEsp32C6C1.ELF_TARGET == ("ELFCLASS32", "EM_RISCV")
    assert NodeEsp32C6C1.BINARY_FIRMWARE_ONLY


@patch("gateway_code.utils.esp.Esp.flash")
def test_node_esp32_c6_c1_flash_elf_refused(esp_flash, tmp_path):
    """An ELF firmware is refused, binary option or not."""
    elf = tmp_path / "firmware.elf"
    elf.write_bytes(b"\x7fELF\x01\x01\x01" + bytes(9))
    node = NodeEsp32C6C1()
    assert node.do_flash(str(elf), binary=False, redirect=False) == 1
    assert node.do_flash(str(elf), binary=True, redirect=False) == 1
    esp_flash.assert_not_called()


@patch("gateway_code.common.wait_tty")
@patch("gateway_code.common.wait_no_tty")
@patch("time.sleep")
@patch("gateway_code.utils.esp.Esp.flash")
def test_node_esp32_c6_c1_flash_binary(esp_flash, _sleep, _no_tty, wait_tty, tmp_path):
    """A binary image is flashed as such, binary option or not (experiment
    start), and so is the idle firmware."""
    esp_flash.return_value = 0
    wait_tty.return_value = 0
    image = tmp_path / "firmware.bin"
    image.write_bytes(b"\xe9\x03\x02\x20" + bytes(12))
    node = NodeEsp32C6C1()
    assert node.do_flash(str(image), binary=False, redirect=False) == 0
    esp_flash.assert_called_with(str(image), True, 0)
    assert node.do_flash(str(image), binary=True, redirect=False) == 0
    esp_flash.assert_called_with(str(image), True, 0)
    assert node.do_flash(None, redirect=False) == 0
    esp_flash.assert_called_with(NodeEsp32C6C1.FW_IDLE, True, 0)


@patch("gateway_code.utils.gpio_line.pulse", return_value=0)
@patch("gateway_code.utils.serial_redirection.SerialRedirection.stop", return_value=0)
@patch("gateway_code.utils.serial_redirection.SerialRedirection.start", return_value=0)
@patch("gateway_code.common.wait_tty", return_value=0)
@patch("gateway_code.common.wait_no_tty", return_value=0)
@patch("time.sleep")
@patch("gateway_code.utils.esp.Esp.flash", return_value=0)
def test_node_esp32_c6_c1_setup_teardown(
    esp_flash, _sleep, _no_tty, _tty, start, stop, pulse, tmp_path
):  # pylint:disable=too-many-arguments
    """Setup flashes the firmware, teardown the idle one, reset pulses GPIO17"""
    image = tmp_path / "firmware.bin"
    image.write_bytes(b"\xe9" + bytes(15))
    node = NodeEsp32C6C1()
    assert node.programmer is node.esp
    assert node.status() == 0

    assert node.setup(str(image)) == 0
    esp_flash.assert_called_with(str(image), True, 0)
    start.assert_called_once()
    stop.assert_not_called()

    assert node.teardown() == 0
    esp_flash.assert_called_with(NodeEsp32C6C1.FW_IDLE, True, 0)
    stop.assert_called_once()

    start.reset_mock()
    stop.reset_mock()
    assert node.flash(str(image), binary=True) == 0
    stop.assert_called_once()
    start.assert_called_once()

    assert node.reset() == 0
    pulse.assert_called_once_with("GPIO17")


def test_node_esp32_c6_c1_missing_file(tmp_path):
    """A file that can't be read isn't an ELF: esptool reports the error"""
    # pylint:disable=import-outside-toplevel
    from gateway_code.open_nodes.node_esp32_c6_c1 import _is_elf

    assert not _is_elf(str(tmp_path / "missing.bin"))
