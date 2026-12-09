"""Tests for the bouncing game host on the home page (UAT finding, 4 Dec).

Players said the host picture and its "Game Host" words were hard to see: they used
the same purple as the page behind them. The host moves over that purple, so it needs
its own colours that stand out from it.

WCAG 2.2 asks for a contrast ratio of at least 4.5:1 for text (1.4.3) and 3:1 for
the outlines of shapes people need to see (1.4.11).
"""
import re
from pathlib import Path

HOME_PAGE = (Path(__file__).parent.parent / "templates" / "index.html").read_text(encoding="utf-8")
PAGE_PURPLE = "#4c51bf"  # the page background the host moves over


def css(selector):
    """The declarations inside one CSS rule on the home page, as a dictionary."""
    match = re.search(r"(?m)^\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", HOME_PAGE)
    assert match, f"No CSS rule for {selector}"
    pairs = (line.split(":", 1) for line in match.group(1).split(";") if ":" in line)
    return {name.strip(): value.strip() for name, value in pairs}


def first_colour(value):
    return re.search(r"#[0-9a-fA-F]{6}\b", value).group(0)


def luminance(hex_colour):
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a, b):
    light, dark = sorted((luminance(a), luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def test_host_label_has_its_own_background():
    # Without one, the words sit straight on the moving purple page.
    assert "background" in css(".host-label")


def test_host_label_text_is_readable():
    rule = css(".host-label")
    assert contrast(first_colour(rule["color"]), first_colour(rule["background"])) >= 4.5


def test_host_picture_outline_stands_out_from_the_page():
    border = css(".cartoon-head")["border"]
    assert contrast(first_colour(border), PAGE_PURPLE) >= 3


def test_host_body_stands_out_from_the_page():
    body = css(".cartoon-body")["background"]
    assert contrast(first_colour(body), PAGE_PURPLE) >= 3
