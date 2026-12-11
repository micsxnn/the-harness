"""A small, text-first browser session for the agent.

Inspired by Obscura's MCP tool loop (navigate, snapshot, click) and by
agent-browser's stable refs: the agent reads a compact text snapshot and acts
on numbered links instead of screenshots. The UI's WebKit panel mirrors the
same page for the user.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Callable

MAX_BYTES = 2_500_000
MAX_TEXT = 18_000
MAX_LINKS = 80
USER_AGENT = "TheHarness/0.2 (+https://github.com/micsxnn/the-harness)"

_BLOCK_TAGS = {
    "p", "div", "section", "article", "header", "footer", "main", "aside", "nav",
    "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "br", "hr", "pre", "blockquote",
    "table", "ul", "ol",
}
_SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "canvas", "iframe"}


class BrowserError(Exception):
    pass


@dataclass
class Link:
    ref: int
    text: str
    url: str
    classes: set[str] = field(default_factory=set)


@dataclass
class Page:
    url: str
    title: str
    text: str
    links: list[Link] = field(default_factory=list)

    def snapshot(self) -> str:
        text = self.text[:MAX_TEXT]
        if len(self.text) > MAX_TEXT:
            text += f"\n… texto truncado ({len(self.text) - MAX_TEXT} caracteres) …"
        lines = [f"# {self.title or self.url}", f"URL: {self.url}", "", text]
        if self.links:
            lines.extend(["", "## Links"])
            for link in self.links[:MAX_LINKS]:
                lines.append(f"[{link.ref}] {link.text or link.url} — {link.url}")
        return "\n".join(lines).strip()


class _Doc(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.parts: list[str] = []
        self.links: list[Link] = []
        self._seen: set[str] = set()
        self._skip = 0
        self._in_title = False
        self._anchor: dict | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if tag == "title":
            self._in_title = True
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "a":
            values = {key.lower(): (value or "") for key, value in attrs}
            href = values.get("href", "").strip()
            if href and not href.lower().startswith(("javascript:", "mailto:", "tel:", "#")):
                self._anchor = {
                    "href": href,
                    "classes": set((values.get("class") or "").split()),
                    "text": [],
                }

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            if self._skip:
                self._skip -= 1
            return
        if self._skip:
            return
        if tag == "title":
            self._in_title = False
            return
        if tag == "a" and self._anchor is not None:
            label = _clean(" ".join(self._anchor["text"]))
            href = self._anchor["href"]
            classes = set(self._anchor.get("classes") or set())
            self._anchor = None
            if label:
                self._add_link(label, href, classes)
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        self.parts.append(data)
        if self._anchor is not None:
            self._anchor["text"].append(data)

    def _add_link(self, label: str, href: str, classes: set[str] | None = None) -> None:
        url = urllib.parse.urljoin(self.base or "", href)
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return
        if url in self._seen or len(self.links) >= MAX_LINKS:
            return
        self._seen.add(url)
        self.links.append(Link(len(self.links) + 1, label, url, classes or set()))

    base: str = ""


def _clean(text: str) -> str:
    text = text.replace("\u00a0", " ")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _decode(content_type: str, raw: bytes | str) -> str:
    if isinstance(raw, str):
        return raw
    charset = "utf-8"
    match = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    if match:
        charset = match.group(1)
    try:
        return raw.decode(charset, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _default_fetch(url: str) -> tuple[str, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        content_type = response.headers.get("content-type", "")
        return content_type, response.read(MAX_BYTES)


class BrowserSession:
    def __init__(
        self,
        fetcher: Callable[[str], tuple[str, bytes | str]] | None = None,
        max_text: int = MAX_TEXT,
    ):
        self.fetcher = fetcher or _default_fetch
        self.max_text = max_text
        self.page: Page | None = None
        self._back: list[Page] = []
        self._forward: list[Page] = []
        self.last_query = ""

    @property
    def url(self) -> str:
        return self.page.url if self.page else ""

    def _load(self, url: str) -> Page:
        try:
            content_type, raw = self.fetcher(url)
        except urllib.error.HTTPError as exc:
            raise BrowserError(f"HTTP {exc.code} ao abrir {url}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise BrowserError(f"falha ao abrir {url}: {exc}") from exc
        body = _decode(content_type, raw)
        doc = _Doc()
        doc.base = url
        try:
            doc.feed(body)
        except Exception:
            pass
        if doc.title_parts:
            title = _clean(" ".join(doc.title_parts))
        else:
            title = urllib.parse.urlparse(url).netloc or url
        text = _clean("".join(doc.parts)) or "(a página não tem texto legível)"
        return Page(url=url, title=title, text=text, links=doc.links)

    @staticmethod
    def _normalize(url: str) -> str:
        raw = str(url or "").strip()
        if not raw:
            raise BrowserError("URL vazia")
        if not re.match(r"^[a-zA-Z][\w+.-]*:", raw):
            raw = "https://" + raw
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise BrowserError("apenas URLs http/https são permitidas")
        return raw

    def open(self, url: str) -> str:
        target = self._normalize(url)
        page = self._load(target)
        if self.page is not None:
            self._back.append(self.page)
        self.page = page
        self._forward.clear()
        return page.snapshot()

    def snapshot(self) -> str:
        return self.page.snapshot() if self.page else "(navegador sem página aberta)"

    def links(self) -> str:
        if not self.page or not self.page.links:
            return "(nenhum link nesta página)"
        return "\n".join(f"[{link.ref}] {link.text or link.url} — {link.url}" for link in self.page.links)

    def click(self, ref: int | str) -> str:
        if not self.page:
            raise BrowserError("abra uma página antes de clicar")
        try:
            wanted = int(ref)
        except (TypeError, ValueError) as exc:
            raise BrowserError("ref precisa ser o número de um link") from exc
        link = next((item for item in self.page.links if item.ref == wanted), None)
        if link is None:
            raise BrowserError(f"link [{wanted}] não existe nesta página")
        return self.open(link.url)

    def back(self) -> str:
        if not self._back:
            return "(não há página anterior)"
        if self.page is not None:
            self._forward.append(self.page)
        self.page = self._back.pop()
        return self.page.snapshot()

    def forward(self) -> str:
        if not self._forward:
            return "(não há próxima página)"
        if self.page is not None:
            self._back.append(self.page)
        self.page = self._forward.pop()
        return self.page.snapshot()

    def find(self, query: str) -> str:
        needle = str(query or "").strip()
        if not needle:
            raise BrowserError("informe o texto a procurar")
        if not self.page:
            return "(navegador sem página aberta)"
        found = [
            line.strip()
            for line in self.page.text.splitlines()
            if needle.casefold() in line.casefold()
        ][:8]
        if not found:
            return f"nenhum resultado para: {needle}"
        return "\n".join(found)

    def search(self, query: str) -> str:
        needle = str(query or "").strip()
        if not needle:
            raise BrowserError("informe o que buscar")
        self.last_query = needle
        url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote_plus(needle)
        page = self._load(url)
        page.title = f"Resultados para: {needle}"
        results = [link for link in page.links if "result__a" in link.classes]
        if results:
            page.links = results
            for index, link in enumerate(page.links, 1):
                link.ref = index
        page.text = "Resultados da busca (use o número do link para abrir):\n" + "\n".join(
            f"[{link.ref}] {link.text}" for link in page.links
        )
        if self.page is not None:
            self._back.append(self.page)
        self.page = page
        self._forward.clear()
        return page.snapshot()
