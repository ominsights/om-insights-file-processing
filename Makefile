.PHONY: install run test clean lint format all

PYTHON = /Library/Frameworks/Python.framework/Versions/3.13/bin/python3
PIP = /Library/Frameworks/Python.framework/Versions/3.13/bin/pip3

install:
	$(PIP) install -r requirements.txt

run:
	$(PYTHON) src/main.py

test:
	pytest

clean:
	find . -type f -name '*.pyc' -delete
	find . -type d -name '__pycache__' -delete

lint:
	flake8 src

format:
	black src

all: install lint format test run