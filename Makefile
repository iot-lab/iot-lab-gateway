BOARD ?= m3
HOST ?= 0.0.0.0
PORT ?= 8080
SERIAL_PORT ?= 20000
CONTROL_NODE_TYPE ?= no
POSARGS ?=
TOXENV ?=

DOCKER_IMAGE ?= fitiotlab/iot-lab-gateway
DOCKER_IMAGE_TEST ?= $(DOCKER_IMAGE)-tests

.PHONY: build-docker-image build-docker-image-test setup-udev-rules \
	    test local-test \
	    integration-test local-integration-test \
	    run local-run \
	    setup-cfg-dir

build-docker-image:
	docker build $(JLINK_CONTEXT) --target dev -t $(DOCKER_IMAGE) .

build-docker-image-test:
	docker build $(JLINK_CONTEXT) --target tests -t $(DOCKER_IMAGE_TEST) .

# Gateway root filesystem images (see rootfs/README.md)
ROOTFS_IMAGE ?= fitiotlab/iot-lab-gateway-rootfs
ROOTFS_TAG ?= $(shell git describe --tags --always --dirty)
ROOTFS_PLATFORMS ?= linux/arm/v7,linux/arm64
# Base image of the root filesystem (iot-lab-open-linux): system, kernels
# and tools of the netbooted nodes
LINUX_BASE_IMAGE ?= fitiotlab/iot-lab-linux-base
LINUX_BASE_TAG ?= latest
# Extracted Segger J-Link software of the target architecture, for the local
# images only: it is not redistributable, the published images don't have it
# (iot-lab-install adds it on the sites)
JLINK_DIR ?=
JLINK_CONTEXT = $(if $(JLINK_DIR),--build-context jlink=$(JLINK_DIR))

ROOTFS_BUILD = docker buildx build --target rootfs \
	--build-arg LINUX_BASE_IMAGE=$(LINUX_BASE_IMAGE):$(LINUX_BASE_TAG) \
	$(JLINK_CONTEXT) \
	-t $(ROOTFS_IMAGE):$(ROOTFS_TAG)

# buildx builder of the multi-platform build: the docker driver of the
# default builder can't build or push multi-platform images
ROOTFS_BUILDER ?= iot-lab-multiarch

.PHONY: rootfs-image-armhf rootfs-image-arm64 rootfs-builder rootfs-push

# Build one platform and load it in the local Docker daemon
rootfs-image-armhf:
	$(ROOTFS_BUILD) --platform linux/arm/v7 --load .

rootfs-image-arm64:
	$(ROOTFS_BUILD) --platform linux/arm64 --load .

# Create the multi-platform builder (docker-container driver) if missing
rootfs-builder:
	docker buildx inspect $(ROOTFS_BUILDER) > /dev/null 2>&1 || \
		docker buildx create --name $(ROOTFS_BUILDER) --driver docker-container

# Build all platforms and push the multi-platform image to the registry
rootfs-push: rootfs-builder
	$(if $(JLINK_DIR),$(error JLINK_DIR is for local images: the J-Link software must not be published))
	$(ROOTFS_BUILD) --builder $(ROOTFS_BUILDER) --platform $(ROOTFS_PLATFORMS) --push .

setup-udev-rules:
	sudo cp bin/rules.d/* /etc/udev/rules.d/.
	sudo udevadm control --reload-rules

setup-cfg-dir:
	cp -R $(PWD)/tests_utils/cfg_dir /tmp/.
	echo $(BOARD) > /tmp/cfg_dir/board_type
	echo $(CONTROL_NODE_TYPE) > /tmp/cfg_dir/control_node_type
	echo $(BOARD)-00 > /tmp/cfg_dir/hostname

test:
	docker run --rm \
		-v $(PWD):/shared \
		-e LOCAL_USER_ID=`id -u $(USER)` \
		-e TOXENV=$(TOXENV) \
		$(DOCKER_IMAGE_TEST) tox $(POSARGS)

integration-test: setup-cfg-dir
	docker run --rm \
		-v $(PWD):/shared \
		-v /dev/iotlab:/dev/iotlab \
		-v /tmp/cfg_dir:/shared/cfg_dir \
		-e LOCAL_USER_ID=`id -u $(USER)` \
		-e IOTLAB_GATEWAY_CFG_DIR=/shared/cfg_dir \
		--privileged \
		$(DOCKER_IMAGE_TEST) tox -e tests $(POSARGS)

GW_USER = test
EXPERIMENT = 123
FOLDERS = consumption radio event sniffer log
WORKDIR= /iotlab/users/$(GW_USER)/.iot-lab/$(EXPERIMENT)

setup-exp-dir:
	rm -rf /tmp/exp_dir; mkdir /tmp/exp_dir;
	for f in $(FOLDERS); do rm -rf /tmp/exp_dir/$$f; mkdir /tmp/exp_dir/$$f; done

DOCKER_CN_MAPPING = 
ifneq (no, $(CONTROL_NODE_TYPE))
DOCKER_CN_MAPPING = -v /dev/ttyCN:/dev/ttyCN
endif

run: setup-cfg-dir setup-exp-dir
	docker run -it --rm \
		-v $(PWD):/shared \
		-v /dev/iotlab:/dev/iotlab \
		$(DOCKER_CN_MAPPING) \
		-v /tmp/cfg_dir:/var/local/config \
		-v /tmp/exp_dir:$(WORKDIR) \
		-p $(PORT):8080 \
		-p $(SERIAL_PORT):20000 \
		--privileged \
		$(DOCKER_IMAGE)

local-test:
	tox

local-integration-test: setup-cfg-dir
	IOTLAB_GATEWAY_CFG_DIR=/tmp/cfg_dir
	tox -e tests

local-run: setup-cfg-dir
	IOTLAB_GATEWAY_CFG_DIR=/tmp/cfg_dir
	bin/scripts/gateway-rest-server $(HOST) $(PORT)

# Get rid of pytest ImportMismatchError for future runs (either locally
# or via docker)
clean-test-files:
	@bash -c "find . -name '*.py[odc]' -type f -delete"
	@bash -c "find . -name '__pycache__' -type d -delete"
	@bash -c "rm -rf *.egg-info .cache .eggs build dist"
