PYTHON ?= python
export PYTHONPATH := engine

.PHONY: test compile

test:
	$(PYTHON) -m unittest discover -s tests -v

compile:
	$(PYTHON) -m compileall -q engine tests
