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


# pylint: disable=missing-docstring
# pylint: disable=protected-access
# pylint >= 1.4
# pylint: disable=too-few-public-methods
# pylint: disable=no-member

import os
import shutil
import tempfile
import unittest

import mock

from gateway_code import config

from . import utils


class TestConfig(unittest.TestCase):

    def test_read_config(self):
        with mock.patch(utils.CFG_VAR_PATH, utils.test_cfg_dir("m3_no_robot")):
            self.assertEqual("m3", config.read_config("board_type"))
            self.assertEqual("m3", config.read_config("board_type", "def"))

            self.assertRaises(IOError, config.read_config, "robot")
            self.assertEqual(None, config.read_config("robot", None))

        with mock.patch(utils.CFG_VAR_PATH, utils.test_cfg_dir("m3_robot")):
            self.assertEqual("m3", config.read_config("board_type"))
            self.assertEqual("turtlebot2", config.read_config("robot"))

    def test_read_config_raw(self):
        with mock.patch(utils.CFG_VAR_PATH, utils.test_cfg_dir("m3_streaming")):
            # unchanged, while read_config lowers and replaces '-'
            self.assertEqual(
                "https://ingest.iot-lab.info:8443", config.read_config_raw("streaming_url")
            )
            self.assertEqual(
                "https://ingest.iot_lab.info:8443", config.read_config("streaming_url")
            )
            self.assertRaises(IOError, config.read_config_raw, "robot")
            self.assertEqual(None, config.read_config_raw("robot", None))

    def test_read_gpios(self):
        with mock.patch(utils.CFG_VAR_PATH, utils.test_cfg_dir("m3_streaming")):
            # invalid lines are ignored
            self.assertEqual(
                [
                    {"name": "gpio1", "source": "control_node", "line": 1},
                    {"name": "gpio2", "source": "control_node", "line": 2},
                ],
                config.read_gpios(),
            )
        with mock.patch(utils.CFG_VAR_PATH, utils.test_cfg_dir("m3_no_robot")):
            self.assertEqual([], config.read_gpios())
        with mock.patch.object(config, "read_config_raw", return_value="{invalid"):
            self.assertEqual([], config.read_gpios())
        with mock.patch.object(config, "read_config_raw", return_value='{"a": 1}'):
            self.assertEqual([], config.read_gpios())

    def test_default_profile(self):
        default_profile_dict = {
            "power": "dc",
            "profilename": "_default_profile",
        }
        self.assertEqual(default_profile_dict, config.DEFAULT_PROFILE)

    @staticmethod
    def _rmfile(file_path):
        try:
            os.remove(file_path)
        except OSError:
            pass

    def test_user_files(self):
        file_path = f"/tmp/test_{os.uname()[1]}"
        self._rmfile(file_path)

        config.create_user_file(file_path)
        self.assertTrue(os.path.exists(file_path))
        config.clean_user_file(file_path)
        self.assertFalse(os.path.exists(file_path))

        config.create_user_file(file_path)
        self.assertTrue(os.path.exists(file_path))
        with open(file_path, "w+") as _file:
            _file.write("DATA\n")
        config.clean_user_file(file_path)
        self.assertTrue(os.path.exists(file_path))  # not empty, still here

        self._rmfile(file_path)


class TestExpFilesDir(unittest.TestCase):
    """Experiment directory in the home of a user, links of the user"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "jdoe")
        os.makedirs(os.path.join(self.home, ".senslab", "42", "consumption"))
        patcher = mock.patch("gateway_code.config.IOTLAB_USERS", self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_link_of_the_cron(self):
        os.symlink(".senslab", os.path.join(self.home, ".iot-lab"))
        self.assertEqual(
            os.path.join(self.home, ".senslab", "42", ""),
            config.exp_files_dir("jdoe", 42),
        )

    def test_real_directory(self):
        os.makedirs(os.path.join(self.home, ".iot-lab"))
        self.assertEqual(
            os.path.join(self.home, ".iot-lab", "42", ""),
            config.exp_files_dir("jdoe", 42),
        )

    def test_link_elsewhere(self):
        os.symlink("/etc", os.path.join(self.home, ".iot-lab"))
        self.assertRaises(ValueError, config.exp_files_dir, "jdoe", 42)

    def test_invalid_names(self):
        for user, exp_id in (("..", 42), ("a/b", 42), ("jdoe", "../1")):
            self.assertRaises(ValueError, config.exp_files_dir, user, exp_id)

    def test_file_link_not_followed(self):
        """A file replaced by a link: not written through"""
        target = os.path.join(self.tmp, "target")
        with open(target, "w") as target_file:
            target_file.write("keep")
        link = os.path.join(self.home, ".senslab", "42", "consumption", "m3-1.oml")
        os.symlink(target, link)
        self.assertRaises(OSError, config.create_user_file, link)
        with open(target) as target_file:
            self.assertEqual("keep", target_file.read())

    def test_create_user_file_truncates(self):
        path = os.path.join(self.home, ".senslab", "42", "consumption", "m3-1.oml")
        with open(path, "w") as old:
            old.write("old data")
        config.create_user_file(path)
        self.assertEqual(0, os.path.getsize(path))
        self.assertEqual(0o666, os.stat(path).st_mode & 0o777)
