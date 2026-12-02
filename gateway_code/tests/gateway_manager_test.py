#! /usr/bin/env python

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


"""
Unit tests for gateway-manager
Complement the 'integration' tests
"""

import os
import unittest

import mock
import pytest

from gateway_code import gateway_manager

from . import utils

# pylint: disable=missing-docstring
# pylint: disable=invalid-name
# pylint: disable=protected-access
# pylint >= 1.4
# pylint: disable=too-few-public-methods
# pylint: disable=no-member


@mock.patch(utils.READ_CONFIG, utils.read_config_mock("m3"))
class TestGatewayManager(unittest.TestCase):

    def test_setup(self):
        """Test running gateway_manager with setup without error"""
        g_m = gateway_manager.GatewayManager()
        g_m.node_flash = mock.Mock(return_value=0)
        assert g_m.setup() == 0

    def test_setup_fail_flash(self):
        """Run setup with a flash fail error"""
        g_m = gateway_manager.GatewayManager()
        g_m.node_flash = mock.Mock(return_value=1)
        with pytest.raises(RuntimeError):
            g_m.setup()

    def test_exp_update_profile_error(self):
        """Update profile with an invalid profile"""

        g_m = gateway_manager.GatewayManager()
        self.assertEqual(1, g_m.exp_update_profile(profile_dict={}))

    # # # # # # # # # # # # # # # # # # # # #
    # Measures folder and files management  #
    # # # # # # # # # # # # # # # # # # # # #

    @mock.patch("gateway_code.config.IOTLAB_USERS", "./iotlab/")
    def test_create_and_del_user_exp_files(self):
        """Create files and clean them"""
        g_m = gateway_manager.GatewayManager()
        g_m._create_user_exp_folders("user", 123)
        g_m._create_user_exp_folders("user", 123)
        exp_files = g_m.create_user_exp_files("m3-1", "user", 123)
        g_m.cleanup_user_exp_files(exp_files)
        g_m._destroy_user_exp_folders("user", 123)
        g_m._destroy_user_exp_folders("user", 123)

    @mock.patch("gateway_code.config.IOTLAB_USERS", "./iotlab/")
    def test__create_user_exp_files_fail(self):
        """Create user_exp files fail"""
        g_m = gateway_manager.GatewayManager()
        self.assertRaises(IOError, g_m.create_user_exp_files, "m3-1", "_user_", "-1")

    def test__cleanup_user_exp_files_fail_cases(self):
        """Trying cleaning up files in different state"""

        g_m = gateway_manager.GatewayManager()
        exp_files = {
            "non_existent": "invalid_path_lala",
            "empty_file": "test_file",
            "non_empty_file": "test_file_2",
        }

        open("test_file", "w").close()
        with open("test_file_2", "w") as test_file:
            test_file.write("test\n")

        g_m.cleanup_user_exp_files(exp_files)

        # no exception
        self.assertFalse(os.path.exists("test_file"))
        self.assertTrue(os.path.exists("test_file_2"))
        os.unlink("test_file_2")


class TestGatewayManagerOutputs(unittest.TestCase):
    """Measures outputs, streaming and GPIO events"""

    def setUp(self):
        read_config = mock.patch(utils.READ_CONFIG, utils.read_config_mock("m3"))
        read_config.start()
        self.addCleanup(read_config.stop)
        self.g_m = gateway_manager.GatewayManager()
        self.g_m.exp_id = 123
        self.g_m.user = "user"
        self.profile = mock.Mock()
        self.profile.outputs = ["oml", "streaming"]
        self.profile.streaming.streams = ["consumption", "event"]
        self.profile.streaming.period = 100
        self.profile.events = None

    @mock.patch("gateway_code.config.IOTLAB_USERS", "./iotlab/")
    def test_create_user_exp_files_outputs(self):
        self.g_m._create_user_exp_folders("user", 123)
        try:
            exp_files = self.g_m.create_user_exp_files("m3-1", "user", 123, ["jsonl"])
            self.assertEqual(
                {"log", "jsonl_consumption", "jsonl_radio", "jsonl_event", "jsonl_sniffer"},
                set(exp_files),
            )
            self.assertTrue(exp_files["jsonl_radio"].endswith("radio/m3-1.jsonl"))

            exp_files = self.g_m.create_user_exp_files("m3-1", "user", 123, [])
            self.assertEqual({"log"}, set(exp_files))

            exp_files = self.g_m.create_user_exp_files("m3-1", "user", 123)
            self.assertEqual({"log", "consumption", "radio", "event", "sniffer"}, set(exp_files))
        finally:
            self.g_m._destroy_user_exp_folders("user", 123)

    @mock.patch("gateway_code.gateway_manager.FluentBit")
    def test_start_streaming(self, fluent_bit_class):
        fluent_bit = fluent_bit_class.return_value
        fluent_bit.start.return_value = 0
        fluent_bit.stop.return_value = 0
        fluent_bit.socket_addr = "127.0.0.1:5170"
        self.g_m.board_cfg.streaming_url = "https://ingest:8443"
        self.g_m.board_cfg.site = "grenoble"
        self.g_m.board_cfg.node_id = "m3_1"

        ret = self.g_m._start_streaming(self.profile, "token")
        self.assertEqual(("127.0.0.1:5170", 100), ret)
        fluent_bit_class.assert_called_with(
            "https://ingest:8443",
            "token",
            123,
            {
                "site": "grenoble",
                "node": "m3-1",
                "archi": "m3",
                "exp_id": 123,
                "user": "user",
            },
            self.profile.streaming,
        )

        self.assertEqual(0, self.g_m._stop_streaming())
        fluent_bit.stop.assert_called_once()
        self.assertIsNone(self.g_m.fluent_bit)
        self.assertEqual(0, self.g_m._stop_streaming())

    @mock.patch("gateway_code.gateway_manager.FluentBit")
    def test_start_streaming_disabled(self, fluent_bit_class):
        self.g_m.board_cfg.streaming_url = "https://ingest:8443"
        # no profile, no streaming output
        self.assertEqual((None, 0), self.g_m._start_streaming(None, "token"))
        self.profile.outputs = ["oml"]
        self.assertEqual((None, 0), self.g_m._start_streaming(self.profile, "token"))
        self.profile.outputs = ["streaming"]
        # no token
        self.assertEqual((None, 0), self.g_m._start_streaming(self.profile, None))
        # no streaming on the node
        self.g_m.board_cfg.streaming_url = None
        self.assertEqual((None, 0), self.g_m._start_streaming(self.profile, "token"))
        fluent_bit_class.assert_not_called()

        # start error
        self.g_m.board_cfg.streaming_url = "https://ingest:8443"
        fluent_bit_class.return_value.start.return_value = 1
        self.assertEqual((None, 0), self.g_m._start_streaming(self.profile, "token"))
        self.assertIsNone(self.g_m.fluent_bit)

    @mock.patch("gateway_code.gateway_manager.GpioEvents")
    def test_gpio_events(self, gpio_events_class):
        gpio_events_class.return_value.start.return_value = 0
        gpio_events_class.return_value.stop.return_value = 0
        self.g_m.control_node.config_gpio_events = mock.Mock(return_value=0)
        self.g_m.board_cfg.gpios = [
            {"name": "gpio0", "source": "control_node", "line": 1},
            {"name": "gpio1", "source": "control_node", "line": 2},
            {"name": "trigger", "source": "gateway", "line": "GPIO17"},
        ]
        self.g_m.exp_files = {"jsonl_event": "/tmp/event.jsonl"}

        # no events
        self.assertEqual(0, self.g_m._start_gpio_events(self.profile, None))
        self.g_m.control_node.config_gpio_events.assert_not_called()

        self.profile.events = mock.Mock(gpios=["gpio1", "trigger"])
        self.assertEqual(0, self.g_m._start_gpio_events(self.profile, "127.0.0.1:5170"))
        self.g_m.control_node.config_gpio_events.assert_called_with([2])
        gpio_events_class.assert_called_with(
            [{"name": "trigger", "source": "gateway", "line": "GPIO17"}],
            "/tmp/event.jsonl",
            "127.0.0.1:5170",
        )

        self.assertEqual(0, self.g_m._stop_gpio_events())
        self.g_m.control_node.config_gpio_events.assert_called_with([])
        gpio_events_class.return_value.stop.assert_called_once()
        self.assertEqual(0, self.g_m._stop_gpio_events())

    def test_update_gpio_events(self):
        self.g_m.control_node.config_gpio_events = mock.Mock(return_value=0)
        self.g_m.board_cfg.gpios = [
            {"name": "gpio0", "source": "control_node", "line": 1},
            {"name": "gpio1", "source": "control_node", "line": 2},
        ]
        self.profile.events = mock.Mock(gpios=["gpio0"])

        # no experiment: nothing started
        self.g_m.experiment_is_running = False
        self.assertEqual(0, self.g_m._update_gpio_events(self.profile))
        self.g_m.control_node.config_gpio_events.assert_not_called()

        self.g_m.experiment_is_running = True
        self.assertEqual(0, self.g_m._update_gpio_events(self.profile))
        self.g_m.control_node.config_gpio_events.assert_called_once_with([1])

        # other lines: the current ones are stopped first
        self.g_m.control_node.config_gpio_events.reset_mock()
        self.profile.events = mock.Mock(gpios=["gpio1"])
        self.assertEqual(0, self.g_m._update_gpio_events(self.profile))
        self.assertEqual(
            [mock.call([]), mock.call([2])],
            self.g_m.control_node.config_gpio_events.call_args_list,
        )
        self.assertEqual([2], self.g_m.cn_gpio_events)

        # profile without events: stopped
        self.g_m.control_node.config_gpio_events.reset_mock()
        self.profile.events = None
        self.assertEqual(0, self.g_m._update_gpio_events(self.profile))
        self.g_m.control_node.config_gpio_events.assert_called_once_with([])
        self.assertEqual([], self.g_m.cn_gpio_events)

    @mock.patch("gateway_code.gateway_manager.GpioEvents")
    def test_update_gpio_events_streaming(self, gpio_events_class):
        gpio_events_class.return_value.start.return_value = 0
        self.g_m.experiment_is_running = True
        self.g_m.exp_files = {"jsonl_event": "/tmp/event.jsonl"}
        self.g_m.fluent_bit = mock.Mock(socket_addr="127.0.0.1:5170")
        self.g_m.board_cfg.gpios = [{"name": "trigger", "source": "gateway", "line": "GPIO17"}]
        self.profile.events = mock.Mock(gpios=["trigger"])

        self.assertEqual(0, self.g_m._update_gpio_events(self.profile))
        gpio_events_class.assert_called_with(
            [{"name": "trigger", "source": "gateway", "line": "GPIO17"}],
            "/tmp/event.jsonl",
            "127.0.0.1:5170",
        )

    @mock.patch("gateway_code.gateway_manager.GpioEvents")
    def test_gpio_events_errors(self, gpio_events_class):
        self.g_m.control_node.config_gpio_events = mock.Mock(return_value=1)
        self.g_m.board_cfg.gpios = [
            {"name": "gpio0", "source": "control_node", "line": 1},
            {"name": "trigger", "source": "gateway", "line": 17},
        ]
        # unknown line
        self.profile.events = mock.Mock(gpios=["gpio3"])
        self.assertEqual(1, self.g_m._start_gpio_events(self.profile, None))
        self.g_m.control_node.config_gpio_events.assert_not_called()

        # control node and gateway errors: nothing to stop
        gpio_events_class.return_value.start.return_value = 1
        self.profile.events = mock.Mock(gpios=["gpio0", "trigger"])
        self.assertEqual(2, self.g_m._start_gpio_events(self.profile, None))
        self.assertEqual([], self.g_m.cn_gpio_events)
        self.assertIsNone(self.g_m.gateway_gpio_events)
        self.assertEqual(0, self.g_m._stop_gpio_events())


class _ElfNode:  # pylint:disable=too-few-public-methods
    """Node flashed with ELF files of its target"""

    ELF_TARGET = ("ELFCLASS32", "EM_ARM")


class _BinaryOnlyNode(_ElfNode):  # pylint:disable=too-few-public-methods
    """Node flashed with binary images only"""

    BINARY_FIRMWARE_ONLY = True


@mock.patch("gateway_code.utils.elftarget.is_compatible_with_node")
def test_firmware_target_ok(is_compatible):
    """The ELF target is checked except for binaries and binary only nodes."""
    check = gateway_manager.GatewayManager._firmware_target_ok  # pylint:disable=protected-access
    is_compatible.return_value = False
    assert not check("fw.elf", _ElfNode)
    is_compatible.assert_called_once_with("fw.elf", _ElfNode)
    is_compatible.reset_mock()
    assert check("fw.bin", _ElfNode, binary=True)
    assert check("fw.bin", _BinaryOnlyNode)
    is_compatible.assert_not_called()


def _manager_with_nodes(open_type, cn_type):
    """GatewayManager with mock nodes, without its configuration"""
    # pylint:disable=import-outside-toplevel
    from threading import RLock

    g_m = gateway_manager.GatewayManager.__new__(gateway_manager.GatewayManager)
    g_m.rlock = RLock()
    g_m.open_node = mock.Mock(TYPE=open_type, BINARY_FIRMWARE_ONLY=True)
    g_m.open_node.flash.return_value = 0
    g_m.control_node = mock.Mock(TYPE=cn_type)
    g_m.control_node.open_stop.return_value = 0
    g_m.control_node.open_start.return_value = 0
    g_m._nodes = {
        "control": g_m.control_node,
        "open": g_m.open_node,
    }  # pylint:disable=protected-access
    return g_m


def test_node_flash_lopy4_power_cycle():
    """A LoPy4 is power cycled after a flash when the control node can"""
    g_m = _manager_with_nodes("lopy4", "rpi3bplus")
    assert g_m.node_flash("open", "fw.bin", True, 0) == 0
    g_m.open_node.flash.assert_called_once_with("fw.bin", True, 0)
    g_m.control_node.open_stop.assert_called_once()
    g_m.control_node.open_start.assert_called_once()

    g_m = _manager_with_nodes("lopy4", "no")
    assert g_m.node_flash("open", "fw.bin", True, 0) == 0
    g_m.control_node.open_stop.assert_not_called()

    g_m = _manager_with_nodes("esp32_c6c1", "rpi3bplus")
    assert g_m.node_flash("open", "fw.bin", True, 0) == 0
    g_m.control_node.open_stop.assert_not_called()


@mock.patch("gateway_code.utils.elftarget.is_compatible_with_node", return_value=False)
def test_node_flash_invalid_target(_is_compatible):
    """An ELF of another target is refused, nothing is flashed"""
    g_m = _manager_with_nodes("m3", "iotlab")
    g_m.open_node.BINARY_FIRMWARE_ONLY = False
    assert g_m.node_flash("open", "fw.elf", False, 0) == 1
    g_m.open_node.flash.assert_not_called()
