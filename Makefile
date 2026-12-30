.PHONY: test

test:
	PYTHONPATH=engine python -m unittest discover -s tests -v
