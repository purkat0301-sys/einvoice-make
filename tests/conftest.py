import copy
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def base():
    """A valid Peppol invoice as a dict; tests copy and break it."""
    return copy.deepcopy(json.loads((ROOT / "examples" / "invoice-fr.json").read_text()))
