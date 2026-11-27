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


"""Common static configuration for the application"""

import json
import os
import stat

STAT_0666 = stat.S_IRUSR | stat.S_IWUSR | stat.S_IRGRP | stat.S_IWGRP | stat.S_IROTH | stat.S_IWOTH

PKG_DIR = os.path.abspath(os.path.dirname(__file__))
STATIC_DIR = os.path.join(PKG_DIR, "static")


def static_path(static_file):
    """Return the 'static_file' relative path"""
    return os.path.join(STATIC_DIR, static_file)


GATEWAY_CONFIG_PATH = os.environ.get("IOTLAB_GATEWAY_CFG_DIR", "/var/local/config/")
GATEWAY_CONFIG_PATH = os.path.abspath(GATEWAY_CONFIG_PATH)

IOTLAB_USERS = os.environ.get("IOTLAB_USERS_DIR", "/iotlab/users")
# Experiment data directory of the users: ~/.iot-lab, a link to the real
# directory ~/.senslab (home_users_sync of iot-lab-install)
USER_DATA_DIR = ".iot-lab"
USER_DATA_REAL_DIR = ".senslab"
EXP_FILES = {
    "consumption": "consumption/{node_id}.oml",
    "radio": "radio/{node_id}.oml",
    "event": "event/{node_id}.oml",
    "sniffer": "sniffer/{node_id}.oml",
    "log": "log/{node_id}.log",
}
# JSON lines files of the measures, same directories as the OML files.
# Experiment files keys: 'jsonl_<stream>'
JSONL_PREFIX = "jsonl_"
JSONL_FILES = {
    "consumption": "consumption/{node_id}.jsonl",
    "radio": "radio/{node_id}.jsonl",
    "event": "event/{node_id}.jsonl",
    "sniffer": "sniffer/{node_id}.jsonl",
}


def exp_files_dir(user, exp_id):
    """Directory of the files of an experiment, with a trailing slash.

    The users own their home: a link there could point the files of the
    gateway anywhere. The gateways mount IOTLAB_USERS with nosymfollow (no
    link followed by any process); the only link resolved, here, is
    ~/.iot-lab to the real directory .senslab. ~/.iot-lab can also be a
    real directory.

    >>> exp_files_dir("../root", 1)
    Traceback (most recent call last):
    ...
    ValueError: invalid user or experiment: '../root' 1
    """
    if "/" in str(user) or str(user) in ("", ".", "..") or "/" in str(exp_id):
        raise ValueError(f"invalid user or experiment: {user!r} {exp_id!r}")
    home = os.path.join(IOTLAB_USERS, user)
    data_dir = os.path.join(home, USER_DATA_DIR)
    if os.path.islink(data_dir):
        target = os.readlink(data_dir)
        if target != USER_DATA_REAL_DIR:
            raise ValueError(f"{data_dir} links to {target!r}, not {USER_DATA_REAL_DIR}")
        data_dir = os.path.join(home, USER_DATA_REAL_DIR)
    return os.path.join(data_dir, str(exp_id), "")


def create_user_file(file_path, mode="w"):
    """Creat a file that can be read and modified by user, not through a
    link (the users can replace it by one)"""
    flags = os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW
    if "a" not in mode:
        flags |= os.O_TRUNC
    file_d = os.open(file_path, flags, STAT_0666)
    try:
        os.fchmod(file_d, STAT_0666)
    finally:
        os.close(file_d)
    return file_path


def clean_user_file(file_path):
    """Clean a user file if empty"""
    try:
        if os.path.getsize(file_path) == 0:
            os.remove(file_path)
    except OSError:
        pass


DEFAULT_PROFILE = json.load(open(static_path("default_profile.json")))


def read_config_raw(key, default=IOError):
    """Read 'key' from config as is (stripped). If 'key' is not present
    raise an IOError if 'default' is not provided."""
    entry = os.path.join(GATEWAY_CONFIG_PATH, key)
    try:
        with open(entry) as _conf:
            return _conf.read().strip()
    except IOError:
        if default is IOError:  # not provided
            raise
        return default


def read_gpios():
    """GPIO lines of the node (conf/gpios, JSON list), empty if none.

    Each line: {"name": "gpio0", "source": "control_node"|"gateway",
    "line": <CN GPIO number or gpiochip line name>}
    """
    try:
        gpios = json.loads(read_config_raw("gpios", "[]"))
    except ValueError:
        return []
    if not isinstance(gpios, list):
        return []
    return [
        gpio
        for gpio in gpios
        if isinstance(gpio, dict)
        and gpio.get("name")
        and gpio.get("source") in ("control_node", "gateway")
        and "line" in gpio
    ]


def read_config(key, default=IOError):
    """Read 'key' from config. If 'key' is not present raise an IOError
    if 'default' is not provided.

    :param key: Return configuration for 'key'
    :param default: return default if provided and 'key' absent
    :raises IOError: when 'key' can't be read and default not provided"""

    entry = os.path.join(GATEWAY_CONFIG_PATH, key)

    try:
        with open(entry) as _conf:
            return _conf.read().strip().lower().replace("-", "_")
    except IOError:
        if default is IOError:  # not provided
            raise
        return default
