Changelog
=========

Version 2.13.2
--------------

+ udev
  - every Segger J-Link probe for the dialout group: the J-Link of the
    openmote-b (product id 0101) was root only, the gateway server could
    not flash it ("Cannot connect to the probe/programmer")

Version 2.13.1
--------------

+ Root filesystem image
  - binutils: objcopy converts the firmware of the nodes flashed with
    J-Link (openmote-b), edbg and cc2538-bsl; missing from 2.13.0, their
    flash failed ("No such file or directory: 'objcopy'")

Version 2.13.0
--------------

+ General
  - Python 3 only: Python 2.7 and 3.5 to 3.9 dropped, Python 3.10 to 3.14
  - pyproject.toml (hatchling) instead of setup.py, code formatted with
    black, isort and ruff
  - Gateways with several open nodes on OpenOCD (serial redirection bound to
    an address)

+ Measures
  - Measures outputs of the profile: OML, JSON lines files and streaming
  - Streaming of the measures with Fluent Bit to the ingest proxy, with the
    destinations of the profile
  - GPIO events of the open nodes: lines of the control node (M3, A8-M3) and
    lines of the gateway (libgpiod, Raspberry Pi gateways), named from gpio0
  - control_node_serial 1.0.0, control node firmware with the GPIO events

+ Open Nodes
  - New Raspberry Pi Pico (rpi-pico) and Raspberry Pi Pico 2 (rpi_pico_2)
  - New Nordic nRF5340 DK (nrf5340dk) and nRF54L15 DK (nrf54l15dk)
  - New Espressif ESP32-C6-DevKitC-1 (esp32_c6c1) and Pycom LoPy4 (lopy4),
    flashed with esptool, binary images only for the ESP32-C6
  - New OpenMote-B (openmoteb), with the Segger J-Link toolchain
  - New ST STM32F746G-DISCO and STM32F7508-DK
  - New Qorvo DWM3001 (dwm3001)
  - DAPLink boards on a common base, DWM1001 on the J-Link base
  - Pycom: expansion board 3.1, erase sequence of MicroPython 1.20.0.rc13,
    consumption measures
  - nRF52, nRF53 and nRF54L: firmwares locking the debug access refused,
    locked nodes recovered
  - J-Link probes with USB PID 0x1025
  - Fox and PhyNode removed

+ Control Nodes
  - New Raspberry Pi 3 B+ control node (rpi3bplus): open node powered through
    its USB port
  - Unique type of the RPi3 control node, open node power commands of the
    "no" control node

+ Gateway images
  - Docker image on Debian trixie with the production tools
  - Root filesystem image of the gateways on iot-lab-linux-base, the gateway
    tools cross-compiled in it, A8 NAND tools and mtd-rw kernel
  - OpenOCD from main (the 2020 revision kept as openocd-legacy), OpenOCD 0.12
    for the rpi-pico nodes
  - Fluent Bit, libgpiod and esptool 4.11; J-Link in the local images only
  - udev rules: GPIO chips and FT2232 of the M3 and A8-M3 for the gateway
    server, no link of the users followed by the gateway

+ Tests and CI
  - GitHub Actions integration tests on the nodes (disabled: self-hosted
    runner offline)
  - Copying header in every file

Version 2.12.0
--------------

+ Open Nodes
  - New ST NUCLEO-WL55JC (nucleo-wl55jc)

+ Tests and CI
  - Fix Zigduino serial latency
  - Add Python3.9 version support

Version 2.11.0
--------------

+ Control Nodes
  - Use external repository

+ Tests and CI
  - Use GitHub actions instead of Travis
  - Fix Python3 encoding support (autotest/integration)
  - Remove Python3.5 version support

Version 2.10.0
--------------

+ General
  - Add Python 3 support

+ Open nodes
  - New Decawave DWM1001 open node (dwm1001)
  - New ST P-NUCLEO-WB55 (nucleo-wb55)
  - New Microchip SAMR34 Xplained Pro (samr34)
  - Use openocd-dev by default
  - samd21/samr21/arduino-zero: drop edbg and use openocd instead
  - Bind Openocd server to any address

+ Utils
  - programmer is verbose by default

+ CI
  - Use prebuilt Docker image from DockerHub instead of building it in Travis

Version 2.9.0
-------------

+ Open nodes
  - New nucleo-f070rb open node
  - New samd21 open node
  - New st-cell02 open node
  - Refactor IoT-LAB ON openocd configuration
  - st-lrwan1 enable dual bank support in openocd configuration

+ Utils
  - Enable remote debugging on boards using JLink
  - Drop support for openocd 0.9
  - Add option for flashing binary firmware instead of only elf

Version 2.8.0
-------------

+ Open nodes
  - Generalize Linux open node support
  - New nrf52832-mdk open node
  - New Pycom open node, only MicroPython supported
  - New LoRaWAN gateway open node
  - Allow flashing of st-ionode while sleeping

+ Utils
  - Refactor programmer tools into a single and generic Programmer

Version 2.7.0
-------------

+ Open nodes
  - New nRF51DK open node
  - New nRF52840MDK open node
  - New FRDM_KW41Z open node
  - New Atmel SAMR30-XPro (samr30) open node
  - Rework inheritance of open nodes: add new NodeOpenOCDBase, NodeJLinkBase,
    NodeEdbgBase, etc. This factorize a lot of code between open nodes
  - node_microbit: fix issue in OpenOCD reset sequence

+ Control nodes
  - Use YepKit modules to control power of open nodes with cn_rpi3

+ Utils
  - Rework openocd_cmd and avrdude_cmd to automatically the right open node
    class
  - Introcuce ExternalProcess to manage background services such as
    serial_redirection
  - mjpg_streamer and rtl_sdr are now based on ExternalProcess
  - add mjpg_streamer_cmd, rtl_sdr_cmd and cc2538_cmd help cli tools

+ Tests and CI
  - add unittests for Zigduino, Firefly, Leonardo, NodeOpenOCDBase and
    NodeEdbgBase nodes
  - add unittests for cn_iotlab and cn_iotlabm3
  - add missing unittests as much as possible (too many to list)
  - test coverage now reaches 90% without integration and 98% with integration
  - all autotest firmwares now include the get_uid commands
  - pytest coverage options are moved from setup.cfg to tox.ini (bug with
    pycharm debugger)
  - codecov is no longer a dependency in tox for integration tests: it is
    installed by default on the gateways

* Misc
  - Remove robot_tests and roomba gateway code

Version 2.6.0
-------------

+ Introduce base classes for open and control nodes
+ Open nodes
  - New nRF52DK open node
  - New nRF52840DK open node
  - New B-L475E-IOT01A2 (st-iotnode) open node
  - Micro:bit is now flashed with openocd
+ Control nodes
  - New IoT-LAB M3 based control node
  - New RPI3 control node with support for open node power control
+ Tests and CI:
  - Tests suite is now run with pytest
  - Fix for code coverage with codecov and Travis
  - Tox: all requirements use local packages for integration tests (e.g WebTest
    package is not installed via the tox environment)
  - Make: tox posargs can be passed via an environment variable


Version 2.5.0
-------------

+ New Arduino-Zero opennode
+ New ST LRWAN1 opennode
+ New Microbit opennode
+ New Zigduino opennode
+ Support for EDBG flasher tool and use with samr21 and arduino-zero
+ Support for PyOCD flasher tool
+ Add docker image and Makefile utils for running full integration tests on a
  local computer
+ Open nodes serial port is now in /dev/iotlab/tty_ONXXX
+ Start MJPG-Streamer daemon (for use with camera on the gateway) only when
  available


Version 2.4.1
-------------

+ Increase flash timeout to 100s
+ Fix pylint 1.7 issues


Version 2.4.0
-------------

+ Update control node firmware to new version:
    - More reliable serial, allows faster monitoring measures
    - Fix 120ppm constant drift
+ Fix samr21 flash timeout
+ Add a logger for cli scripts, helps debugging on boards


Version 2.3.0
-------------

### Features ###

+ Add samr21-xpro board support
+ Autotests:
    - Verify that all open nodes features have been tested, should help detect
      missing tests in autotests.
    - Add a test that verifies only `leds_on` and `leds_off`.


Version 2.2.0
-------------

### Features ###

+ Verify firmware elf target before using them.
  Invalid firmware may be uploaded, mainly with custom nodes so fail early.
+ Reject concurrent requests on `gateway_manager` instead of waiting for
  termination. Ensures only one REST request is processed at a time.
  Prevent the server to be blocked and crash on many requests if one is stuck
  infinitely.
+ verify open nodes classes implementation for given AUTOTESTS in firmware.

### Bug fixing ###

- Ensure `serial_redirection` gets stopped. It rarely does not close on
  SIGTERM. So try several sigterms/sigint and then sigkill.
- Wait a bit before using leonardo tty when visible, as may not be ready.

### Tests ###

+ Release udev rules before running integration tests. Will allow running tests
  with new nodes implementation.
+ Catch all REST methods exceptions and display a stacktrace, will help debug
  errors instead of only showing the 500 error.
+ Fix permissions just before running integration tests to make it work when
  doing `release python_test`.
+ Add `post_install` and `udev_rules_install` setup.py and fabric commands.


Version 2.1.1
-------------

+ Fix: `node_leonardo` wait tty ready, add some delay.


Version 2.1.0
-------------

### Bug fixing ###

* Add a timeout for flashing/reset nodes.
* Do terminate or kill for `cn_serial_interface` as it sometimes does not stop.

### Features ###

* Upgrade to oml2.11 and rebuild oml header at each compilation.
* Put openocd 'target/stm32f1x.cfg' as an option as it not required for all
  nodes. Wont be needed for samr21x-pro nodes.

### Tests ###

* Use texstfixtures.LogCapture for testing logs instead of mock.
* Fix integration tests with openocd-0.9
* Don't crash autotest on no return from 'echo'


Version 2.0.1
-------------

+ Fix Pylint 1.5 messages


Version 2.0.0
-------------

 + Reorganize all 'nodes' implementation to makes adding new archis easier.
   Architectures specific code is now in `open_nodes` with one module per node.
   (Romain Jayles)
 + Use a `serial_redirection` for a8 nodes boot debug.
 + Disable Battery charge on control node. Batteries are now removed.

### Add new architectures support ###

 + HiKoB Fox
 + Arduino Leonardo

### Tests ###

 + Use WebTest for rest server, this tests that the correct REST method is used
 + Improve `integration_fabfile.py` to run on all hosts by default and run all in
   one command.
 + Run c tests from 'tox'


Version 1.0.0
-------------

 + Reorganize code so `gateway_manager` depends on `nodes` which then depends
   on `utils`
 * Clean tests for new classes.
 * Allow select tests with nose attribute
 * Move 'cli' implementations in a 'utils' submodule


Version 0.4.0b
--------------

 * Node debugger
 * Adapt update_profile to experiment handler new request

 * Cleanup setup.py and use tox for managing tests

- 0.4.1b: Fix setup.py
- 0.4.2b: Fix static files not released at install
+ 0.4.3b: Replace log debug by log info on gateway_manager commands


Version 0.3
-----------

 * Support M3/A8 architecture
 * Experiment start/stop
 * Serial port redirection
 * Node flash/update
 * Control Node monitoring
 * Monitoring profile update

### Control Node features ###

 * Power management
 * Power consumption monitoring
 * Radio rssi monitoring
 * Radio sniffer with ZEP encapsulation
