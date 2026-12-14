"""Richer image-led website design document tests."""
from __future__ import annotations

from app.services.website_generator import build_design_document


def test_builder_creates_hero_and_three_distinct_card_image_slots():
    concept = {
        "name": "Solar Horizon",
        "layout_key": "market",
        "palette": ["#101820", "#F2F4F3", "#3FAF87", "#F2B65D"],
        "head": "Make clean energy visible",
        "secs": ["Solar systems", "Energy storage", "Installation"],
        "section_copy": [
            "Explore solar systems designed around the energy needs of modern homes.",
            "Understand how stored power can support a more resilient energy setup.",
            "See how a considered installation brings the complete system together.",
        ],
        "extra": {
            "section_copy": [
                "Explore solar systems designed around the energy needs of modern homes.",
                "Understand how stored power can support a more resilient energy setup.",
                "See how a considered installation brings the complete system together.",
            ]
        },
        "cta": "Explore solar",
    }

    doc = build_design_document(
        concept,
        prompt="A solar energy website for homeowners",
    )
    elements = [element for group in doc.groups for element in group.kids]
    images = [element for element in elements if element.type == "image"]

    assert [element.name for element in images] == [
        "Hero image",
        "Card 1 image",
        "Card 2 image",
        "Card 3 image",
    ]
    for title, copy in zip(concept["secs"], concept["section_copy"]):
        assert any(
            element.type == "text" and element.text == title
            for element in elements
        )
        assert any(
            element.type == "text" and element.text == copy
            for element in elements
        )

    # Every visual has usable responsive geometry for the Studio and export renderer.
    for image in images:
        assert image.g.desktop.w > 0 and image.g.desktop.h > 0
        assert image.g.tablet.w > 0 and image.g.tablet.h > 0
        assert image.g.mobile.w > 0 and image.g.mobile.h > 0
