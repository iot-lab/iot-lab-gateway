#! /usr/bin/env python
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


"""Gateway manager"""

import errno
import os
import re
import shutil
import time
from threading import RLock, Timer

from gateway_code import board_config, common, config, gateway_logging
from gateway_code.autotest import autotest
from gateway_code.common import logger_call, wait_no_tty, wait_tty
from gateway_code.profile import Profile
from gateway_code.utils import elftarget
from gateway_code.utils.fluent_bit import FluentBit
from gateway_code.utils.gpio_events import GpioEvents

LOGGER = gateway_logging.LOGGER


class GatewayManager:  # pylint:disable=too-many-instance-attributes
    """Gateway Manager class,

    Manages experiments, open node and control node"""

    def __init__(self, log_folder=".", log_stdout=False):
        gateway_logging.init_logger(log_folder, log_stdout)

        self.board_cfg = board_config.BoardConfig()
        self.rlock = RLock()

        # Nodes instance
        self.open_node = self.board_cfg.board_class()
        self.control_node = self.board_cfg.cn_class(
            self.board_cfg.node_id, self.board_cfg.default_profile
        )
        self._nodes = {"control": self.control_node, "open": self.open_node}

        # current experiment infos
        self.exp_id = None
        self.user = None
        self.exp_files = {}

        self.experiment_is_running = False
        self.user_log_handler = None
        self.timeout_timer = None

        # measures streaming and GPIO events of the current experiment
        self.fluent_bit = None
        self.cn_gpio_events = []
        self.gateway_gpio_events = None

    @logger_call("Gateway Manager : Setup")
    def setup(self):
        """Run commands that might crash
        Must be run before running other commands"""
        # Setup control node
        ret = self.node_flash("control", None)  # Flash default
        if ret != 0:
            raise RuntimeError(f"Control node flash failed: 'ret:{ret}'")
        return ret

    @staticmethod
    def _board_require_power_cycle(board):
        """nrf52dk, nrf52840dk and lopy4 require a power cycle after exp_start.

        >>> GatewayManager._board_require_power_cycle("nrf52dk")
        True
        >>> GatewayManager._board_require_power_cycle("nrf52840dk")
        True
        >>> GatewayManager._board_require_power_cycle("nrf52840mdk")
        False
        >>> GatewayManager._board_require_power_cycle("m3")
        False
        """
        return (
            re.match("^nrf52[0-9]{0,3}dk$", board) is not None
            or re.match("^lopy4$", board) is not None
        )

    # R0913 too many arguments 6/5
    @common.synchronous("rlock")
    @logger_call("Gateway Manager : Start experiment")
    def exp_start(
        self,
        user,
        exp_id,
        firmware_path=None,
        profile_dict=None,
        timeout=0,
        token=None,
    ):  # pylint: disable=R0913,R0917
        """
        Start an experiment

        :param exp_id: experiment id
        :param user: user running the experiment
        :param firmware_path: path of the firmware file to use, can be None
        :param profile_dict: monitoring profile
        :param timeout: Experiment expiration timeout. On 0 no timeout.
        :param token: experiment token, required to stream the measures

        Experiment start steps

        1) Prepare Gateway: User experiment files and log:
        2) Prepare Control node: Start communication and power on open node
        3) Prepare Open node: Check OK, setup firmware and serial redirection
        4) Configure Control Node Profile and experiment
        5) Set Experiment expiration timer

        """
        if self.experiment_is_running:
            LOGGER.debug("Experiment running. Stop previous experiment")
            self.exp_stop()

        try:
            profile = self.board_cfg.profile_from_dict(profile_dict)
        except ValueError as err:
            LOGGER.error("%r", err)
            return 1
        if not self._firmware_target_ok(firmware_path, self.open_node):
            LOGGER.error("Invalid firmware target, aborting experiment.")
            return 1

        ret_val = 0

        self.experiment_is_running = True
        self.exp_id = exp_id
        self.user = user

        if (
            self.board_cfg.robot_type == "turtlebot2" or self.board_cfg.cn_class.TYPE == "no"
        ):  # pragma: no cover
            LOGGER.info("Create user exp folder")
            self._create_user_exp_folders(user, exp_id)

        outputs = profile.outputs if profile is not None else list(Profile.DEFAULT_OUTPUTS)
        self.exp_files = self.create_user_exp_files(self.board_cfg.node_id, user, exp_id, outputs)

        # Create user log
        self.user_log_handler = gateway_logging.user_logger(self.exp_files["log"])
        LOGGER.addHandler(self.user_log_handler)
        LOGGER.info("Start experiment: %s-%i", user, exp_id)

        # Measures streaming, before the control node sends them
        socket_addr, stream_period_ms = self._start_streaming(profile, token)

        # Init ControlNode
        ret_val += self.control_node.start(
            self.exp_id, self.exp_files, socket_addr, stream_period_ms
        )

        # with Pycom boards, trigger 2 power-cycle to ensure REPL is correctly
        # started
        if self.open_node.TYPE == "pycom" and self.control_node.TYPE != "no":
            for _ in range(2):
                LOGGER.debug("Power cycle %s board", self.open_node.TYPE)
                ret_val += self.control_node.open_stop()
                ret_val += wait_no_tty(self.open_node.TTY, timeout=10)
                ret_val += self.control_node.open_start()
                ret_val += wait_tty(self.open_node.TTY, LOGGER, timeout=10)
        # Configure Open Node
        ret_val += self.open_node.setup(firmware_path)
        # Configure experiment and monitoring on ControlNode
        ret_val += self.control_node.start_experiment(profile)
        ret_val += self._start_gpio_events(profile, socket_addr)

        # nrf52dk, nrf52840dk and lopy4 need a power cycle before their serial
        # even after idle_firmware flash
        if self._board_require_power_cycle(self.open_node.TYPE):
            LOGGER.info("Power cycle node %s", self.control_node.node_id.replace("_", "-"))
            ret_val += self.control_node.open_stop()
            ret_val += self.control_node.open_start()

        if timeout != 0:
            LOGGER.debug("Setting timeout to: %d", timeout)
            self.timeout_timer = Timer(timeout, self._timeout_exp_stop, args=(exp_id, user))
            self.timeout_timer.start()
        LOGGER.info("Start experiment succeeded")
        return ret_val

    @common.synchronous("rlock")
    def _timeout_exp_stop(self, exp_id, user):
        """Run exp_stop after timeout.

        Should stop only if experiment is the same as the experiment
        that started the timer"""
        LOGGER.info("Timeout experiment: %r %r", user, exp_id)
        if (self.exp_id, self.user) != (exp_id, user):
            return

        LOGGER.info("Still running. Stop exp")
        try:
            self.exp_stop()
        except EnvironmentError as err:
            print("EnvironmentError", err)
            if err.errno == errno.EWOULDBLOCK:
                LOGGER.warning("timeout_exp_stop would block hope its OK")
                return
            raise

    @common.synchronous("rlock")
    @logger_call("Gateway Manager : Stop experiment")
    def exp_stop(self):
        """
        Stop the current running experiment

        Experiment stop steps

        1) Clear expiration timeout
        2) Stop OpenNode experiment and reset profile
        3) Cleanup OpenNode
        4) Stop control node
        5) Cleanup empty user experiment files
        """
        LOGGER.info("Stop experiment")

        if not self.experiment_is_running:
            LOGGER.warning("No experiment running. Don't stop")
            return 0
        ret_val = 0
        if self.timeout_timer is not None:
            self.timeout_timer.cancel()
            self.timeout_timer = None

        # Cleanup Control node Monitoring and experiment #
        ret_val += self._stop_gpio_events()
        ret_val += self.control_node.stop_experiment()
        # Pycom TTY must be available before it's teared down.
        if self.open_node.TYPE == "pycom":
            wait_tty(self.open_node.TTY, LOGGER, timeout=10)
        # Cleanup open node
        ret_val += self.open_node.teardown()
        # Stop control node interaction
        self.control_node.stop()
        # Stream the last measures, after the control node stopped sending
        ret_val += self._stop_streaming()

        # Remove empty user experiment files
        self.cleanup_user_exp_files(self.exp_files)
        self.exp_files = {}

        # Reset configuration
        self.exp_id = None
        self.user = None
        self.experiment_is_running = False

        LOGGER.info("Stop experiment succeeded")
        LOGGER.removeHandler(self.user_log_handler)
        self.user_log_handler = None

        return ret_val

    @common.synchronous("rlock")
    def exp_update_profile(self, profile_dict):
        """Update the experiment profile"""
        LOGGER.info("Update experiment profile")

        try:
            profile = self.board_cfg.profile_from_dict(profile_dict)
        except ValueError as err:
            LOGGER.error("%r", err)
            ret = 1
        else:
            ret = self.control_node.configure_profile(profile)
            ret += self._update_gpio_events(profile)

        if ret != 0:  # pragma: no cover
            LOGGER.error("Update experiment profile failed")
        return ret

    @common.synchronous("rlock")
    @logger_call("Gateway Manager : Start open node power")
    def open_power_start(self, power=None):
        """Power on the open node"""
        LOGGER.info("Open power start")
        ret = self.control_node.open_start(power)
        if ret != 0:  # pragma: no cover
            LOGGER.error("Open power start failed")
        return ret

    @common.synchronous("rlock")
    @logger_call("Gateway Manager : Stop open node power")
    def open_power_stop(self, power=None):
        """Power off the open node"""
        LOGGER.info("Open power stop")
        ret = self.control_node.open_stop(power)
        if ret != 0:  # pragma: no cover
            LOGGER.error("Open power stop failed")
        return ret

    @common.synchronous("rlock")
    def open_debug_start(self):
        """Start open node debugger"""
        LOGGER.info("Open node debugger start")

        ret = self._nodes["open"].debug_start()
        if ret != 0:  # pragma: no cover
            LOGGER.error("Open node debugger start failed")
        return ret

    @common.synchronous("rlock")
    def open_debug_stop(self):
        """Stop open node debugger"""
        LOGGER.info("Open node debugger stop")

        ret = self._nodes["open"].debug_stop()
        if ret != 0:  # pragma: no cover
            LOGGER.error("Open node debugger stop failed")
        return ret

    @common.synchronous("rlock")
    @logger_call("Gateway Manager : Soft reset of open node")
    def node_soft_reset(self, node):
        """
        Reset the given node using reset pin

        :param node: Node type in {'control', 'open'}
        """
        assert node in ["control", "open"], "Invalid node type"
        LOGGER.info("Node %s reset", node)

        ret = self._nodes[node].reset()

        if ret != 0:  # pragma: no cover
            LOGGER.error("Reset failed on %s node: %d", node, ret)
        return ret

    @staticmethod
    def _firmware_target_ok(firmware_path, node, binary=False):
        """Whether the firmware can be given to `node`: an ELF of its target,
        or anything for a binary file and the nodes flashed with binary
        images only (BINARY_FIRMWARE_ONLY, they check the file themselves)
        """
        if binary or getattr(node, "BINARY_FIRMWARE_ONLY", False):
            return True
        return elftarget.is_compatible_with_node(firmware_path, node)

    @common.synchronous("rlock")
    @logger_call("Gateway Manager : Flash of node")
    def node_flash(self, node, firmware_path, binary=False, offset=0):
        """
        Flash the given firmware on the given node

        :param node: Node name in {'control', 'open'}
        :param firmware_path: Path to the firmware to be flashed on `node`.
        :param binary: The given file is a binary file
        :param offset: The offset at which to flash the binary file
        """
        assert node in ["control", "open"], "Invalid node name"
        LOGGER.info("Flash firmware on %s node: %s", node, firmware_path)

        target_node = self._nodes[node]

        if not self._firmware_target_ok(firmware_path, target_node, binary):
            LOGGER.error("Invalid firmware target, not flashing.")
            return 1

        ret = target_node.flash(firmware_path, binary, offset)
        if ret != 0:  # pragma: no cover
            LOGGER.error("Flash firmware failed on %s node: %d", node, ret)
        # With Pycom boards, trigger 1 power-cycle to ensure tty alias is correctly setup
        if self.open_node.TYPE == "lopy4" and self.control_node.TYPE != "no":
            LOGGER.debug("Power cycle %s board", self.open_node.TYPE)
            ret += self.control_node.open_stop()
            ret += self.control_node.open_start()
        return ret

    @common.synchronous("rlock")
    def auto_tests(self, channel, blink, flash, gps):
        """Run Auto-tests on nodes and gateway"""
        autotest_manager = autotest.AutoTestManager(self)
        return autotest_manager.auto_tests(channel, blink, flash, gps)

    @common.synchronous("rlock")
    def status(self):
        """Run a node sanity status check"""
        ret = 0
        ret += self.control_node.status()
        ret += self.open_node.status()
        return ret

    @common.synchronous("rlock")
    def sleep(self, seconds):
        """Sleep `seconds` seconds."""
        time.sleep(seconds)
        return 0

    # Experiment files and folder management methods

    def _start_streaming(self, profile, token):
        """Start the measures streaming if the profile asks for it

        Streaming errors don't stop the experiment: logged in the user log.
        :returns: (socket_addr, stream_period_ms), socket_addr None if no
                  streaming
        """
        if profile is None or "streaming" not in profile.outputs:
            return None, 0
        if self.board_cfg.streaming_url is None:
            LOGGER.error("Streaming not available on this node, measures not streamed")
            return None, 0
        if not token:
            LOGGER.error("No experiment token, measures not streamed")
            return None, 0

        labels = {
            "site": self.board_cfg.site or "",
            # the name of the node for the users, m3-1 (node_id: m3_1)
            "node": self.board_cfg.node_id.replace("_", "-"),
            "archi": self.open_node.TYPE,
            "exp_id": self.exp_id,
            "user": self.user,
        }
        self.fluent_bit = FluentBit(
            self.board_cfg.streaming_url,
            token,
            self.exp_id,
            labels,
            profile.streaming,
        )
        if self.fluent_bit.start():
            LOGGER.error("Streaming start failed, measures not streamed")
            self.fluent_bit = None
            return None, 0
        return self.fluent_bit.socket_addr, profile.streaming.period

    def _stop_streaming(self):
        """Stop the measures streaming"""
        if self.fluent_bit is None:
            return 0
        ret = self.fluent_bit.stop()
        self.fluent_bit = None
        return ret

    def _start_gpio_events(self, profile, socket_addr):
        """Start the events of the profile GPIO lines (conf/gpios)

        Control node lines are configured on the control node, gateway lines
        are read on the gateway.
        """
        if profile is None or profile.events is None:
            return 0
        lines = {gpio["name"]: gpio for gpio in self.board_cfg.gpios}
        unknown = [name for name in profile.events.gpios if name not in lines]
        if unknown:
            LOGGER.error("No GPIO line %s on this node, events not started", unknown)
            return 1

        selected = [lines[name] for name in profile.events.gpios]
        cn_lines = [gpio["line"] for gpio in selected if gpio["source"] == "control_node"]
        gateway_lines = [gpio for gpio in selected if gpio["source"] == "gateway"]

        ret_val = 0
        if cn_lines:
            ret = self.control_node.config_gpio_events(cn_lines)
            ret_val += ret
            if ret == 0:
                self.cn_gpio_events = cn_lines
        if gateway_lines:
            self.gateway_gpio_events = GpioEvents(
                gateway_lines,
                self.exp_files.get(config.JSONL_PREFIX + "event"),
                socket_addr,
            )
            ret = self.gateway_gpio_events.start()
            ret_val += ret
            if ret:
                self.gateway_gpio_events = None
        return ret_val

    def _stop_gpio_events(self):
        """Stop the GPIO events"""
        ret_val = 0
        if self.cn_gpio_events:
            ret_val += self.control_node.config_gpio_events([])
            self.cn_gpio_events = []
        if self.gateway_gpio_events is not None:
            ret_val += self.gateway_gpio_events.stop()
            self.gateway_gpio_events = None
        return ret_val

    def _update_gpio_events(self, profile):
        """GPIO events of the updated profile in place of the current ones

        The outputs stay those of the start of the experiment: the events go
        to the files and streaming started with it.
        """
        if not self.experiment_is_running:
            return 0
        socket_addr = self.fluent_bit.socket_addr if self.fluent_bit is not None else None
        ret_val = self._stop_gpio_events()
        ret_val += self._start_gpio_events(profile, socket_addr)
        return ret_val

    @staticmethod
    def create_user_exp_files(node_id, user, exp_id, outputs=Profile.DEFAULT_OUTPUTS):
        """Create user experiment files with 0666 permissions

        The log file, the OML files with the 'oml' output, the JSON lines
        files ('jsonl_<stream>' keys) with the 'jsonl' output.
        """

        exp_dir = config.exp_files_dir(user, exp_id)
        exp_files = {}

        for name, exp_file in config.EXP_FILES.items():
            if name != "log" and "oml" not in outputs:
                continue
            file_path = os.path.join(exp_dir, exp_file.format(node_id=node_id))
            exp_files[name] = config.create_user_file(file_path)

        if "jsonl" in outputs:
            for stream, exp_file in config.JSONL_FILES.items():
                file_path = os.path.join(exp_dir, exp_file.format(node_id=node_id))
                exp_files[config.JSONL_PREFIX + stream] = config.create_user_file(file_path)

        return exp_files

    @staticmethod
    def cleanup_user_exp_files(exp_files):
        """Delete empty user experiment files"""
        for exp_file in exp_files.values():
            config.clean_user_file(exp_file)

    # Exp folders creation used in tests

    @staticmethod
    def _create_user_exp_folders(user, exp_id):
        """Create a user experiment folders

        On turtelbots nodes, the folders can't be created by exp handler
        Also useful for integration tests
        """
        exp_files_dir = config.exp_files_dir(user, exp_id)
        for file_dir in config.EXP_FILES:
            try:
                os.makedirs(exp_files_dir + file_dir)
            except OSError:
                pass

    @staticmethod
    def _destroy_user_exp_folders(user, exp_id):
        """Destroy a user experiment folder

        Used in integration tests.
        Implemented here after the '_create' method for completeness"""
        exp_files_dir = config.exp_files_dir(user, exp_id)
        try:
            shutil.rmtree(exp_files_dir)
        except OSError:
            pass
