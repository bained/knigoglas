"""Четене на EPUB структурата.

ВАЖНО: книгата е нарязана на страници (``split_000..384.htm``), НЕ на глави.
Един ``.htm`` може да съдържа само половината от един ден. Затова единственият
надежден източник на структура е ``toc.ncx``: взимаме подредените navPoint-и и
за всяка глава събираме HTML-а от нейния файл до файла на СЛЕДВАЩИЯ navPoint.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NCX_NS = {"ncx": "http://www.daisy.org/z3986/2005/ncx/"}
OPF_NS = {"opf": "http://www.idpf.org/2007/opf"}

MONTHS_BG = {
    "ЯНУАРИ": 1, "ФЕВРУАРИ": 2, "МАРТ": 3, "АПРИЛ": 4, "МАЙ": 5, "ЮНИ": 6,
    "ЮЛИ": 7, "АВГУСТ": 8, "СЕПТЕМВРИ": 9, "ОКТОМВРИ": 10, "НОЕМВРИ": 11,
    "ДЕКЕМВРИ": 12,
}

# "3 Януари. Гласът" / "1 Януари. Открийте призванието си"
DAY_RE = re.compile(r"^\s*(\d{1,2})\s+([А-Яа-я]+)\.\s*(.+)$")


class EpubBook:
    """Достъп до съдържанието на EPUB файла."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"Липсва EPUB файл: {self.path}")
        self._zip = zipfile.ZipFile(self.path)

    # -- ниско ниво --------------------------------------------------------
    def read(self, name: str) -> str:
        return self._zip.read(name).decode("utf-8", "replace")

    def names(self) -> list[str]:
        return self._zip.namelist()

    def close(self) -> None:
        self._zip.close()

    def __enter__(self) -> "EpubBook":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- съдържание --------------------------------------------------------
    def opf_name(self) -> str:
        """Намира .opf файла през META-INF/container.xml."""
        container = self.read("META-INF/container.xml")
        m = re.search(r'full-path="([^"]+)"', container)
        return m.group(1) if m else "content.opf"

    def _opf_dir(self) -> str:
        """Директорията на .opf (напр. ``OPS/``) — спрямо нея са относителните пътища."""
        name = self.opf_name()
        return name.rsplit("/", 1)[0] + "/" if "/" in name else ""

    def _join(self, href: str) -> str:
        """Превръща относителен към .opf път в пълен път от корена на zip."""
        if not href:
            return href
        if href.startswith("/"):
            return href.lstrip("/")
        return self._opf_dir() + href

    def _find(self, filename: str) -> str | None:
        """Намира файл по име навсякъде в архива (за устойчивост при подпапки)."""
        for n in self.names():
            if n == filename or n.endswith("/" + filename):
                return n
        return None

    def metadata(self) -> dict[str, str]:
        """Заглавие и автор от .opf (за ID3 таговете)."""
        root = ET.fromstring(self.read(self.opf_name()))
        out: dict[str, str] = {}
        for tag, key in (("title", "title"), ("creator", "author")):
            el = root.find(f".//{{http://purl.org/dc/elements/1.1/}}{tag}")
            if el is not None and el.text:
                out[key] = el.text.strip()
        return out

    def spine_order(self) -> list[str]:
        """Редът на файловете според <spine> в .opf (пълни пътища от корена)."""
        root = ET.fromstring(self.read(self.opf_name()))
        manifest = {
            item.get("id"): item.get("href")
            for item in root.findall(".//opf:manifest/opf:item", OPF_NS)
        }
        order = []
        for ref in root.findall(".//opf:spine/opf:itemref", OPF_NS):
            href = manifest.get(ref.get("idref"))
            if href:
                order.append(self._join(href))
        return order

    def nav_points(self) -> list[tuple[str, str]]:
        """Връща [(заглавие, пълен href)] в реда от toc.ncx.

        Устойчиво на подпапки: търси ``toc.ncx`` където и да е (напр. ``OPS/``).
        Ако няма toc.ncx (някои EPUB 3), връща празен списък — тогава се ползва spine.
        """
        ncx = self._find("toc.ncx")
        if not ncx:
            return []
        root = ET.fromstring(self.read(ncx))
        points: list[tuple[str, str]] = []
        for nav in root.findall(".//ncx:navPoint", NCX_NS):
            label = nav.find("ncx:navLabel/ncx:text", NCX_NS)
            content = nav.find("ncx:content", NCX_NS)
            if label is None or content is None:
                continue
            title = re.sub(r"\s+", " ", (label.text or "")).strip()
            href = re.sub(r"#.*$", "", content.get("src") or "")
            if title and href:
                points.append((title, self._join(href)))
        return points


def parse_day(title: str) -> tuple[int | None, int | None]:
    """'3 Януари. Гласът' -> (1, 3). 'Предговор' -> (None, None)."""
    m = DAY_RE.match(title)
    if not m:
        return None, None
    month = MONTHS_BG.get(m.group(2).upper())
    return month, int(m.group(1))


def parse_month(title: str) -> int | None:
    """'ЯНУАРИ. Житейската ви задача' -> 1."""
    first = title.split(".")[0].strip().upper()
    return MONTHS_BG.get(first)
