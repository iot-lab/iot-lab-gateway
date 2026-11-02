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


"""
Profile module, implementing the 'Profile' class
and methods to convert it to config commands
"""

# pylint:disable=too-many-arguments,too-few-public-methods

import re


class Profile:
    """Experiment monitoring Profile"""

    # Measures outputs: OML files, JSON lines files, streaming
    OUTPUTS = ("oml", "jsonl", "streaming")
    DEFAULT_OUTPUTS = ("oml",)

    def __init__(
        self,
        open_node_type,
        profilename,
        power,
        consumption=None,
        radio=None,
        outputs=None,
        streaming=None,
        events=None,
        **_kwargs,
    ):  # pylint:disable=unused-argument,R0917
        self.profilename = profilename
        self.power = power

        self.consumption = None
        self.radio = None
        self.outputs = self._outputs(outputs)
        self.streaming = None
        self.events = None

        _current = None
        try:
            # add consumption (it needs power_source and alim)
            if consumption is not None:
                _current = "consumption"
                self.consumption = Consumption(open_node_type.ALIM, source=power, **consumption)
            # add radio
            if radio is not None:
                _current = "radio"
                self.radio = Radio(**radio)
            # add streaming, default configuration when streaming is an output
            if streaming is not None or "streaming" in self.outputs:
                _current = "streaming"
                self.streaming = Streaming(**(streaming or {}))
            # add events
            if events is not None:
                _current = "events"
                self.events = Events(**events)

        except TypeError as err:
            raise ValueError(f"Error in {_current} arguments {err}")

    @classmethod
    def _outputs(cls, outputs):
        """Validated outputs list, the default outputs if None"""
        if outputs is None:
            return list(cls.DEFAULT_OUTPUTS)
        assert isinstance(outputs, list), "Outputs"
        for output in outputs:
            assert output in cls.OUTPUTS, f"Output {output}"
        return list(dict.fromkeys(outputs))

    @classmethod
    def from_dict(cls, open_node_type, profile_dict):
        """Create Profile object from `profile_dict` and `open_node_type`
        If profile_dict is None, None is returned
        :raises: ValueError on invalid profile_dict"""
        if profile_dict is None:
            return None
        try:
            return Profile(open_node_type, **profile_dict)
        except (ValueError, TypeError, AssertionError) as err:
            raise ValueError(f"Invalid profile: {err}")


class Consumption:
    """Consumption monitoring configuration"""

    choices = {
        "consumption": {
            "period": [140, 204, 332, 588, 1100, 2116, 4156, 8244],
            "average": [1, 4, 16, 64, 128, 256, 512, 1024],
        },
        "alim": ("3.3V", "5V"),
    }

    def __init__(
        self,
        alim,
        source,
        period,
        average,
        power=False,
        voltage=False,
        current=False,
    ):  # pylint:disable=R0917
        _err = "Required values period/average for consumption measure."
        assert period is not None and average is not None, _err
        period = int(period)
        average = int(average)

        assert period in self.choices["consumption"]["period"], "Period"
        assert average in self.choices["consumption"]["average"], "Average"
        assert alim in self.choices["alim"], "Alim"

        self.source = alim if source == "dc" else "BATT"
        self.period = period
        self.average = average

        self.power = power
        self.voltage = voltage
        self.current = current


class Streaming:
    """Streaming configuration

    :param period: streamed consumption downsampling period in ms, 0 for none
    :param streams: streamed measures, all of them by default
    :param destinations: names of the destinations of the user, the ingest
                         proxy forwards the measures there; iotlab (the
                         hosted database) by default
    """

    STREAMS = ("consumption", "radio", "event")
    # Full rate consumption can't be stored by the database (ms timestamps)
    DEFAULT_PERIOD = 100
    MAX_PERIOD = 3600 * 1000
    DEFAULT_DESTINATIONS = ("iotlab",)
    DESTINATION_PATTERN = r"^[0-9A-Za-z_-]{1,32}$"

    def __init__(self, period=DEFAULT_PERIOD, streams=None, destinations=None):
        period = int(period)
        assert 0 <= period <= self.MAX_PERIOD, "Period"
        if streams is None:
            streams = list(self.STREAMS)
        assert isinstance(streams, list) and streams, "Streams"
        for stream in streams:
            assert stream in self.STREAMS, f"Stream {stream}"
        if destinations is None:
            destinations = list(self.DEFAULT_DESTINATIONS)
        assert isinstance(destinations, list) and destinations, "Destinations"
        for destination in destinations:
            assert isinstance(destination, str) and re.match(
                self.DESTINATION_PATTERN, destination
            ), f"Destination {destination}"

        self.period = period
        self.streams = list(dict.fromkeys(streams))
        self.destinations = list(dict.fromkeys(destinations))


class Events:
    """GPIO events configuration

    :param gpios: GPIO lines names, as in the node configuration (conf/gpios)
    """

    def __init__(self, gpios):
        assert isinstance(gpios, list) and gpios, "Gpios"
        for gpio in gpios:
            assert isinstance(gpio, str) and gpio, "Gpio"
        self.gpios = list(dict.fromkeys(gpios))


class Radio:
    """Radio monitoring configuration"""

    choices = {
        "radio": {"channels": range(11, 27)},
        "rssi": {"num_per_channel": range(0, 256), "period": range(1, 2**16)},
        "sniffer": {"period": range(0, 2**16)},
    }

    def __init__(self, mode, channels, period=None, num_per_channel=None):
        # power=None, pkt_size=None
        assert channels, "No channels"
        for channel in channels:
            assert channel in self.choices["radio"]["channels"], "Channel"

        self.mode = mode
        self.channels = channels
        self.period = period

        # RSSI + Injection
        self.num_per_channel = num_per_channel

        # Noise + Injection
        # self.power = None
        # Injection
        # self.pkt_size = None

        self._is_valid()

    def _is_valid(self):
        """raise ValueError if self is not a 'valid' configuration"""

        # Channels not empty
        # all channels must be in [11, 26]

        #
        # Mode
        #
        # RSSI
        if self.mode == "rssi":
            _err = "Required 'channels/period' for radio rssi measure"
            assert self.period is not None and self.channels is not None, _err

            # num_per_channels is required when multiple channels are given
            _err = "Required 'num_per_channels' as multiple channels provided"
            assert len(self.channels) == 1 or self.num_per_channel != 0, _err
            assert self.period in self.choices["rssi"]["period"], "Period"
            assert (
                self.num_per_channel in self.choices["rssi"]["num_per_channel"]
            ), "Num per channel"

        # Sniffer
        elif self.mode == "sniffer":
            self.period = self.period or 0

            # num_per_channels is required when multiple channels are given
            _err = "Required 'period' as multiple channels provided"

            assert self.period in self.choices["sniffer"]["period"], "Period"
            # period only if there are more than 1 channel
            assert bool(self.period) == (len(self.channels) != 1), "Period"
            assert self.num_per_channel is None, "Num per channel"

        assert self.mode in ("rssi", "sniffer"), "Mode"
