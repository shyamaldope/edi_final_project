"""Aadhaar masking (CLAUDE.md rule 6). All numbers here are made up."""

import logging

import pytest

from app.core.pii import AadhaarMaskingFilter, last4, mask_aadhaar


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("1234 5678 9012", "XXXX XXXX 9012"),
        ("1234-5678-9012", "XXXX XXXX 9012"),
        ("123456789012", "XXXX XXXX 9012"),
        ("Aadhaar: 9999 8888 7777, name Priya", "Aadhaar: XXXX XXXX 7777, name Priya"),
        ("two: 111122223333 and 4444 5555 6666", "two: XXXX XXXX 3333 and XXXX XXXX 6666"),
    ],
)
def test_masks_aadhaar_formats(raw: str, masked: str) -> None:
    assert mask_aadhaar(raw) == masked


@pytest.mark.parametrize(
    "text",
    [
        "1234567890123456",  # 16 digits (e.g. a card number) is not an Aadhaar
        "12345678901",  # 11 digits
        "1234 5678-9012",  # mixed separators are not the Aadhaar layout
        "income 250000 for year 2026",
        "",
    ],
)
def test_leaves_other_numbers_alone(text: str) -> None:
    assert mask_aadhaar(text) == text


def test_last4() -> None:
    assert last4("1234 5678 9012") == "9012"
    with pytest.raises(ValueError):
        last4("12345")


def test_logging_filter_masks_message_and_args(caplog: pytest.LogCaptureFixture) -> None:
    logger = logging.getLogger("test.pii")
    caplog.handler.addFilter(AadhaarMaskingFilter())
    with caplog.at_level(logging.INFO, logger="test.pii"):
        logger.info("direct 1234 5678 9012")
        logger.info("as arg %s", "123456789012")
    assert "5678" not in caplog.text
    assert caplog.text.count("XXXX XXXX 9012") == 2
