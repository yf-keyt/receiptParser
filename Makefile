PYTHON ?= python3
CLANG ?= xcrun clang

BUILD_DIR := bin
HELPER := $(BUILD_DIR)/receipt_vision
HELPER_SRC := native/receipt_vision.m
CONVERTER := $(BUILD_DIR)/receipt_convert
CONVERTER_SRC := native/receipt_convert.m

.PHONY: build test clean run

build: $(HELPER) $(CONVERTER)

$(HELPER): $(HELPER_SRC)
	mkdir -p $(BUILD_DIR)
	$(CLANG) -fobjc-arc -O2 \
		-framework Foundation \
		-framework Vision \
		-framework CoreGraphics \
		-framework ImageIO \
		-o $(HELPER) $(HELPER_SRC)

$(CONVERTER): $(CONVERTER_SRC)
	mkdir -p $(BUILD_DIR)
	$(CLANG) -fobjc-arc -O2 \
		-framework Foundation \
		-framework CoreGraphics \
		-framework ImageIO \
		-o $(CONVERTER) $(CONVERTER_SRC)

test:
	$(PYTHON) -m unittest discover -s Tests -p 'test_*.py'

run: build
	$(PYTHON) -m receipt_parser

clean:
	rm -rf $(BUILD_DIR) __pycache__ receipt_parser/__pycache__ Tests/__pycache__
