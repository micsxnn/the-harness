from __future__ import annotations

import unittest

from the_harness.core.browser import BrowserError, BrowserSession


PAGE = """<!doctype html>
<html><head><title>Exemplo</title><style>.x { color: red }</style></head>
<body>
<nav><a href="/nav">Menu</a></nav>
<script>window.secret = "não deve aparecer";</script>
<h1>Bem-vindo</h1>
<p>Texto principal com <a href="/docs">documentação</a>.</p>
<a href="https://example.org/outra">Outra página</a>
<a href="javascript:alert(1)">Perigo</a>
</body></html>"""

OTHER = """<html><head><title>Outra</title></head><body><p>Segunda página</p></body></html>"""


class FakeFetcher:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def __call__(self, url: str):
        self.urls.append(url)
        if "duckduckgo" in url:
            return "text/html", """<html><body>
            <a class="result__a" href="https://a.example/">Resultado A</a>
            <a class="result__a" href="https://b.example/">Resultado B</a>
            </body></html>""".encode()
        if url.rstrip("/") == "https://example.org/outra":
            return "text/html", OTHER.encode()
        if url.endswith("/docs"):
            return "text/html", OTHER.encode()
        return "text/html", PAGE.encode()


class BrowserTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fetcher = FakeFetcher()
        self.browser = BrowserSession(fetcher=self.fetcher)

    def test_open_returns_readable_snapshot_with_numbered_links(self) -> None:
        text = self.browser.open("https://exemplo.com")
        self.assertIn("Bem-vindo", text)
        self.assertIn("Texto principal", text)
        self.assertNotIn("não deve aparecer", text)
        self.assertNotIn("color: red", text)
        self.assertIn("[1] Menu", text)
        self.assertIn("/docs", text)
        self.assertNotIn("javascript:", text)
        self.assertIn("URL: https://exemplo.com", text)

    def test_click_follows_a_ref_and_back_returns(self) -> None:
        self.browser.open("https://exemplo.com")
        text = self.browser.click(1)
        self.assertIn("Menu", text)
        self.assertIn("https://exemplo.com/nav", self.fetcher.urls[-1])
        back = self.browser.back()
        self.assertIn("Bem-vindo", back)
        forward = self.browser.forward()
        self.assertIn("Menu", forward)

    def test_click_rejects_unknown_ref(self) -> None:
        self.browser.open("https://exemplo.com")
        with self.assertRaises(BrowserError):
            self.browser.click(99)

    def test_find_returns_snippets(self) -> None:
        self.browser.open("https://exemplo.com")
        result = self.browser.find("principal")
        self.assertIn("principal", result.lower())
        self.assertEqual(self.browser.find("inexistente"), "nenhum resultado para: inexistente")

    def test_search_uses_duckduckgo_and_returns_results(self) -> None:
        text = self.browser.search("harness de agentes")
        self.assertIn("Resultado A", text)
        self.assertIn("https://a.example/", text)
        self.assertTrue(any("duckduckgo" in url for url in self.fetcher.urls))
        self.assertIn("Bem-vindo", self.browser.click(1))  # navegou para A

    def test_open_rejects_non_http_schemes(self) -> None:
        with self.assertRaises(BrowserError):
            self.browser.open("file:///etc/passwd")
        with self.assertRaises(BrowserError):
            self.browser.open("script:alert(1)")


if __name__ == "__main__":
    unittest.main()
