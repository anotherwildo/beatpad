# Used by Fedora Copr's "make_srpm" build method:
#   make -f .copr/Makefile srpm outdir=<dir> spec=<spec>
# Builds a source RPM from the checked-out commit.
#  - packaging/beatpad.spec (the app, the default): version from pyproject.toml
#  - packaging/beatpad-plugin.spec (the plugin): version from plugin/Cargo.toml;
#    the Rust crates are downloaded here and put in the source RPM, so the
#    build itself runs offline.

TOP     := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/..)
outdir  ?= $(TOP)/dist
spec    ?= $(TOP)/packaging/beatpad.spec

ifeq ($(notdir $(spec)),beatpad-plugin.spec)
NAME    := beatpad-plugin
VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' $(TOP)/plugin/Cargo.toml | head -1)
else
NAME    := beatpad
VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' $(TOP)/pyproject.toml)
endif
SPEC    := $(TOP)/packaging/$(NAME).spec

srpm:
	dnf -y install git-core rpm-build $(if $(filter beatpad-plugin,$(NAME)),cargo python3 xz)
	git config --global --add safe.directory '*'
	mkdir -p $(outdir)
ifeq ($(NAME),beatpad-plugin)
	rm -rf $(outdir)/vendor-work && mkdir -p $(outdir)/vendor-work
	cd $(TOP)/plugin && cargo vendor --locked $(outdir)/vendor-work/vendor \
		| sed 's|directory = ".*"|directory = "vendor"|' > $(outdir)/vendor-work/vendor-config.toml
	cd $(TOP)/plugin && python3 packaging/trim-vendor.py . $(outdir)/vendor-work/vendor
	tar -cJf $(outdir)/$(NAME)-vendor-$(VERSION).tar.xz -C $(outdir)/vendor-work vendor
	rm -rf $(outdir)/src-work && mkdir -p $(outdir)/src-work/$(NAME)-$(VERSION)
	git -C $(TOP) archive HEAD | tar -x -C $(outdir)/src-work/$(NAME)-$(VERSION)
	cp $(outdir)/vendor-work/vendor-config.toml $(outdir)/src-work/$(NAME)-$(VERSION)/plugin/
	tar -czf $(outdir)/$(NAME)-$(VERSION).tar.gz -C $(outdir)/src-work $(NAME)-$(VERSION)
	rm -rf $(outdir)/vendor-work $(outdir)/src-work
else
	git -C $(TOP) archive --format=tar.gz --prefix=$(NAME)-$(VERSION)/ \
		-o $(outdir)/$(NAME)-$(VERSION).tar.gz HEAD
endif
	rpmbuild -bs $(SPEC) \
		--define "pkg_version $(VERSION)" \
		--define "_sourcedir $(outdir)" \
		--define "_srcrpmdir $(outdir)"

.PHONY: srpm
