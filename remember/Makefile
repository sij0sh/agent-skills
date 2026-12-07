.PHONY: setup test lint

setup:
	python3 -m pip install -r requirements.txt -r requirements-dev.txt

test:
	python3 -m unittest discover -s tests -v

lint:
	ruff check .
