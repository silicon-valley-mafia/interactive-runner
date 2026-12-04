# Extra target for OpenLane 1's Makefile: make -s -f Makefile -f ci.mk ci_image  -> the image `make mount` uses.
.PHONY: ci_image
ci_image:
	@echo $(OPENLANE_IMAGE_NAME)-$(DOCKER_ARCH)
