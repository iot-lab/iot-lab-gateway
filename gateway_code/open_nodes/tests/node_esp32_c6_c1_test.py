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
    """The ESP32-C6 is a RISC-V core."""
    assert NodeEsp32C6C1.ELF_TARGET == ("ELFCLASS32", "EM_RISCV")


@patch("gateway_code.utils.esp.Esp.flash")
def test_node_esp32_c6_c1_flash_elf_refused(esp_flash):
    """An ELF firmware is refused, esptool is not called."""
    node = NodeEsp32C6C1()
    assert node.do_flash("firmware.elf", binary=False, redirect=False) == 1
    esp_flash.assert_not_called()


@patch("gateway_code.common.wait_tty")
@patch("gateway_code.common.wait_no_tty")
@patch("time.sleep")
@patch("gateway_code.utils.esp.Esp.flash")
def test_node_esp32_c6_c1_flash_binary(esp_flash, _sleep, _no_tty, wait_tty):
    """A binary firmware, and the idle firmware, are flashed with esptool."""
    esp_flash.return_value = 0
    wait_tty.return_value = 0
    node = NodeEsp32C6C1()
    assert node.do_flash("firmware.bin", binary=True, redirect=False) == 0
    esp_flash.assert_called_with("firmware.bin", True, 0)
    assert node.do_flash(None, redirect=False) == 0
    esp_flash.assert_called_with(NodeEsp32C6C1.FW_IDLE, True, 0)
