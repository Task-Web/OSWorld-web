"""Locally bundled examples for when a licensed product photo is unavailable."""

from pathlib import Path
import re


ART_DIRECTORY = Path(__file__).with_name("data") / "illustrations"
LUGGAGE_IMAGES = {
    "hard-large", "soft-cabin", "hard-olive", "soft-burgundy", "soft-red",
    "hard-blue", "hard-orange", "set-orange", "set-rust", "set-black",
}
PRODUCT_IMAGES = (
    (r"\bberet\b", "beret"),
    (r"\b(?:baseball|performance|sports) cap\b", "cap"),
    (r"\bblanket\b", "blanket"),
    (r"\b(?:neck gaiter|gaiters|bandana)\b", "gaiter"),
    (r"\b(?:scarf.*(?:beanie|mittens)|mittens set)\b", "scarf-set"),
    (r"\b(?:webbed|stretch|waist) belt\b", "belt"),
    (r"\bbottle\b", "bottle"),
    (r"\bumbrellas?\b", "umbrella"),
    (r"\b(?:short.sleeve|t.shirt|tee)\b", "tee"),
    (r"\b(?:knit sweater|knit jumper|knit pullover)\b", "sweater"),
    (r"\b(?:hiking|walking) boots?\b", "boot"),
    (r"\bquilted ankle bootie\b", "ankle-boot"),
    (r"\b(?:running shoes|running trainers)\b", "running-shoe"),
    (r"\b(?:sneakers|trainers)\b", "trainer"),
    (r"\bbackpack\b", "backpack"),
    (r"\b(?:duffel|duffle|holdall)\b", "duffel"),
    (r"\btote\b", "tote"),
    (r"\bshoulder (?:bag|handbag)\b", "handbag"),
    (r"\bpacking cubes?\b", "packing-cubes"),
    (r"\b(?:neck pillow|travel pillow)\b", "travel-pillow"),
)
ART_NAMES = frozenset(
    LUGGAGE_IMAGES
    | {name for _, name in PRODUCT_IMAGES}
    | {"blanket-navy", "umbrella-yellow", "backpack-olive"}
)


def example(item: dict) -> str | None:
    """Select by visible product form. The image remains a marked example."""
    name = item["name"].casefold()
    colour = item["colour"].casefold()
    specs = item["specs"]
    if item["category"] == "Luggage":
        shell = specs.get("shell", "").casefold()
        form = specs.get("format", "").casefold()
        if "set" in form or ("luggage set" in name and "hard and soft" in name):
            if "burnt orange" in colour:
                return "set-rust"
            return "set-orange" if {"orange", "sunset"} & set(colour.split()) else "set-black"
        if "soft" in shell:
            if "red" in colour:
                return "soft-red"
            return "soft-cabin" if form == "cabin" else "soft-burgundy"
        if "hard" in shell:
            return next(
                (asset for word, asset in (
                    ("blue", "hard-blue"), ("orange", "hard-orange"),
                    ("green", "hard-olive"), ("olive", "hard-olive"),
                ) if word in colour),
                "hard-large",
            )
    if "blanket" in name and "navy" in colour:
        return "blanket-navy"
    if "umbrella" in name and "yellow" in colour:
        return "umbrella-yellow"
    if "backpack" in name and ("olive" in colour or "green" in colour):
        return "backpack-olive"
    return next((asset for pattern, asset in PRODUCT_IMAGES if re.search(pattern, name)), None)
