"""Tests for the fault tables."""

import pytest

from custom_components.saj_local_web.faults import (
    FAULT_NAMES,
    FaultCategory,
    categorize,
    decode_codes,
)

ALL_BITS = 0xFFFFFFFF


def test_every_code_has_a_name() -> None:
    """The three words together hold every known code, once each."""
    codes = [decode_codes(words) for words in ((ALL_BITS, 0, 0), (0, ALL_BITS, 0))]
    codes.append(decode_codes((0, 0, ALL_BITS)))

    assert codes[0] | codes[1] | codes[2] == set(FAULT_NAMES)
    assert sum(map(len, codes)) == len(FAULT_NAMES) == 82


@pytest.mark.parametrize(
    ("words", "codes"),
    [
        ((0, 0, 0), set()),
        ((1, 0, 0), {33}),
        ((1 << 7, 0, 0), set()),  # Bit without a code
        ((1 << 31, 0, 0), {81}),
        ((-(1 << 31), 0, 0), {81}),  # The same word, with sign
        ((0, 1, 0), {1}),
        ((0, 0, 1), {50}),
        ((0, 0, 1 << 31), {82}),
        ((0, 58720256, 58720256), {24, 25, 26, 73, 74, 75}),
        ((0, 10752, 86016), {10, 12, 14, 62, 64, 66}),
    ],
)
def test_decode_codes(words: tuple[int, int, int], codes: set[int]) -> None:
    """Each bit of the three words is a fault code."""
    assert decode_codes(words) == codes


@pytest.mark.parametrize(
    ("category", "codes"),
    [
        (FaultCategory.INSULATION, {31, 83}),
        (FaultCategory.RESIDUAL_CURRENT, {6, 27, 57}),
        (FaultCategory.GRID_OUTAGE, {24, 25, 26, 73, 74, 75}),
        (
            FaultCategory.GRID_VOLTAGE,
            {9, 10, 11, 12, 13, 14, 15, 16, 17, 51, 52, 53, 61, 62, 63, 64, 65, 66},
        ),
        (
            FaultCategory.GRID_FREQUENCY,
            {18, 19, 20, 21, 22, 23, 54, 55, 56, 67, 68, 69, 70, 71, 72},
        ),
        (FaultCategory.TEMPERATURE, {3, 4}),
        (FaultCategory.PV_INPUT, {39, 40, 76, 77, 78, 79, 80, 82, 84}),
        (
            FaultCategory.INTERNAL,
            {1, 2, 5, 7, 8, 28, 29, 30, 32, 33, 34, 35, 36, 37, 38}
            | {41, 42, 43, 45, 46, 47, 48, 50, 58, 59, 60, 81},
        ),
    ],
)
def test_category_of_each_code(category: FaultCategory, codes: set[int]) -> None:
    """Every code belongs to the category of the reference document."""
    assert {code for code in FAULT_NAMES if categorize({code}) is category} == codes


@pytest.mark.parametrize(
    ("codes", "category"),
    [
        (set(), FaultCategory.INTERNAL),
        # A power cut also leaves low voltages: the cut is what matters.
        ({10, 12, 14, 24, 25, 26}, FaultCategory.GRID_OUTAGE),
        # Faults that may be dangerous go before those of the grid.
        ({24, 27}, FaultCategory.RESIDUAL_CURRENT),
    ],
)
def test_category_of_several_codes(codes: set[int], category: FaultCategory) -> None:
    """A fault gets the most important category of its codes."""
    assert categorize(codes) is category
