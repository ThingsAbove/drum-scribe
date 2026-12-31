import pytest
from fastapi import HTTPException

from app.main import optional_bpm


def test_optional_bpm_accepts_blank_and_valid_values():
    assert optional_bpm(None) is None
    assert optional_bpm("") is None
    assert optional_bpm("  ") is None
    assert optional_bpm("120") == 120.0


def test_optional_bpm_rejects_out_of_range_values():
    with pytest.raises(HTTPException):
        optional_bpm("241")
