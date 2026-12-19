from pathlib import Path

from .catalogue import CATALOGUE
from .illustrations import ART_DIRECTORY, ART_NAMES, example
from .server import MEDIA_ITEMS


def test_every_illustration_is_bundled_as_webp():
    assert {file.stem for file in ART_DIRECTORY.glob("*.webp")} == ART_NAMES
    for name in ART_NAMES:
        payload = (ART_DIRECTORY / f"{name}.webp").read_bytes()
        assert payload.startswith(b"RIFF") and payload[8:12] == b"WEBP"


def test_product_form_and_colour_select_distinct_examples():
    expected = {
        "B079J7RG4W.jpg": "cap",
        "B082KMBW7N.jpg": "beret",
        "B07P23WKQC.jpg": "blanket-navy",
        "B07GNWRVW8.jpg": "set-orange",
        "B0727Y1CFN.jpg": "set-rust",
        "B0727XS1XC.jpg": "hard-blue",
        "B07HM5ZXCG.jpg": "soft-red",
    }
    assert {name: example(MEDIA_ITEMS[name]) for name in expected} == expected


def test_unclassified_products_do_not_display_an_unrelated_example():
    item = next(
        row for row in CATALOGUE
        if Path(row.get("image", "")).name == "B07THHQ2N2.jpg"
    )
    assert example(item) is None
