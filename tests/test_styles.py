"""The dashboard's styling is part of Doppler, and matches the pages.

    python -m unittest discover tests
"""

import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
PAGES = [*sorted((WEB / "templates").glob("*.html")), *sorted((WEB / "static").glob("*.js"))]


class StylesTest(unittest.TestCase):
    def test_no_page_loads_scripts_or_styles_from_elsewhere(self):
        for page in PAGES:
            self.assertNotRegex(page.read_text(encoding="utf-8"), r"<(script|link)[^>]+(src|href)=[\"']https?:", page.name)

    def test_every_class_is_in_the_stylesheet(self):
        """Fails when `make styles` was not run after using a new class."""
        styles = (WEB / "static" / "tailwind.css").read_text(encoding="utf-8")
        styles = styles.replace("\\2c ", ",").replace("\\", "")
        for page in PAGES:
            for classes in re.findall(r"class=\"([^\"]*)\"", page.read_text(encoding="utf-8")):
                # Only those that cannot be anything but Tailwind's: bg-[#fff], sm:flex.
                for name in re.findall(r"(?<![\w-])(?:[a-z-]+:)*!?[a-z-]+-\[[^\]\s$]+\]|(?<![\w-])(?:sm|md|lg|hover|focus):[\w/.!-]+(?=[\s\"]|$)", classes):
                    self.assertTrue(name in styles, f"{name} in {page.name}: run `make styles`")


if __name__ == "__main__":
    unittest.main()
