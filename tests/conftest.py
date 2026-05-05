import os
import sys

# Make the project root importable so the tests can find helpers.py,
# constants.py, agents/, etc. without having to install the project.
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
