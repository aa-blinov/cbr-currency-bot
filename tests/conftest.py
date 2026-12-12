from pathlib import Path

import pytest


@pytest.fixture
def cbr_xml_data() -> str:
    """The captured CBR document in tests/data/."""
    path = Path(__file__).parent / "data" / "cbr_response.xml"
    return path.read_text(encoding="utf-8")
