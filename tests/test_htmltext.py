from __future__ import annotations

import unittest

from helpers import ROOT  # noqa: F401

from hermes_web_strip.htmltext import html_to_text


class HtmlTextTests(unittest.TestCase):
    def test_strips_script_style_and_keeps_visible_text(self):
        title, text = html_to_text("""<!doctype html>
        <html><head><title>Hello World</title>
        <script>secret = "nope";</script>
        <style>body { color: red; }</style>
        </head>
        <body>
        <h1>Welcome</h1>
        <p>Visible paragraph with <b>bold</b> text.</p>
        <div>A second block.</div>
        <noscript>hidden noscript</noscript>
        <svg><text>icon</text></svg>
        </body></html>""")
        self.assertEqual(title, "Hello World")
        self.assertIn("Welcome", text)
        self.assertIn("Visible paragraph", text)
        self.assertIn("bold", text)
        self.assertIn("A second block", text)
        self.assertNotIn("nope", text)
        self.assertNotIn("color: red", text)
        self.assertNotIn("hidden noscript", text)
        self.assertNotIn("icon", text)

    def test_empty_and_plainish(self):
        title, text = html_to_text("")
        self.assertEqual(title, "")
        self.assertEqual(text, "")
        title, text = html_to_text("just text")
        self.assertEqual(text, "just text")
