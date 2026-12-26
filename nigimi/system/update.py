"""Обновление самой программы: найти новую сборку, скачать, сверить с отпечатком и запустить установщик."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import subprocess
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from xml.etree import ElementTree

import certifi

from .. import REPO, __version__
from ..core import log, paths
from ..core.i18n import tr
from . import autostart

LOG = log.get("update")
# Спрашиваем по номеру хранилища, а не по имени. Если его хозяин сменит имя, старое сможет занять
# чужой человек, и «обновление» пришло бы от него. Номер же остаётся навсегда.
REPO_ID = 1384193389
RELEASES = f"https://api.github.com/repositories/{REPO_ID}/releases?per_page=10"
FEED = f"https://github.com/{REPO}/releases.atom"
ATOM = "{http://www.w3.org/2005/Atom}"
SETUP = "Nigimi_Setup.exe"
# До 1.0 номера шли от 2.0 до 3.3.0-beta.2, потом счёт начался заново. Эти выпуски старше любого нынешнего
OLD = re.compile(r"2\.0|v3\.[0-3]\.0-beta\.\d+")
CHUNK = 64 * 1024
TRIES = 6  # столько обрывов подряд, без единого нового байта, считаем отсутствием интернета


@dataclass(frozen=True)
class Release:
    """Сборка на GitHub. Пустая версия: новее нашей ничего нет."""

    version: str = ""
    page: str = ""
    url: str = ""
    size: int = 0
    digest: str = ""
    test: bool = False

    @property
    def ready(self) -> bool:
        """Можно ли поставить её самим. Без отпечатка файл не с чем сверить."""
        return bool(self.url.startswith("https://") and self.size and self.digest)


def version_key(text: str) -> tuple:
    """1.1 новее, чем 1.1-beta.2, а та новее 1.1-beta.1."""
    main, _, tail = text.lstrip("vV").partition("-")
    numbers = [int(n) for n in re.findall(r"\d+", main)][:3]
    return (*numbers, *[0] * (3 - len(numbers)), 0 if tail else 1, *[int(n) for n in re.findall(r"\d+", tail)])


def trust() -> ssl.SSLContext:
    """Каким подписям сайтов верим: тем, что знает Windows, и ещё списку Mozilla.

    Недостающие Windows докачивает, только когда спросит её собственная программа, а у Chrome и Яндекса списки
    свои. На компьютере, где пользуются одним Chrome, Python мог бы не узнать GitHub."""
    known = ssl.create_default_context()
    known.load_verify_locations(certifi.where())
    # антивирус, который проверяет сайты, ставит вместо подписи свою, и она не всегда оформлена строго
    known.verify_flags &= ~ssl.VERIFY_X509_STRICT
    return known


def _open(url: str, start: int = 0, method: str = "GET"):
    """Открывает адрес с нужного байта."""
    headers = {"User-Agent": "Nigimi"} | ({"Range": f"bytes={start}-"} if start else {})
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers, method=method), timeout=20,
                                  context=trust())


def read(item: dict) -> Release:
    """Сборка из ответа GitHub."""
    file = next((a for a in item.get("assets") or [] if a.get("name") == SETUP), {})
    told = str(file.get("digest") or "").removeprefix("sha256:")
    noted = re.search(r"SHA-256: `([0-9a-f]{64})`", str(item.get("body") or ""))
    digest = told or (noted[1] if noted else "")
    return Release(str(item.get("tag_name", "")).lstrip("vV"), str(item.get("html_url", "")),
                   str(file.get("browser_download_url", "")), int(file.get("size") or 0),
                   digest if re.fullmatch(r"[0-9a-f]{64}", digest) else "", bool(item.get("prerelease")))


def read_feed(data: bytes) -> list[Release]:
    """Сборки из ленты выпусков. Размера файла в ней нет."""
    found = []
    for entry in ElementTree.fromstring(data).iter(ATOM + "entry"):
        home, _, tag = entry.findtext(ATOM + "id", "").rpartition("/")
        link = entry.find(ATOM + "link")
        if link is None or OLD.fullmatch(tag) or not home.endswith(f":Repository/{REPO_ID}"):  # под нашим именем уже чужое хранилище
            continue
        page, version = link.get("href", ""), tag.lstrip("vV")
        noted = re.search(r"SHA-256:\s*(?:<[^>]*>)*([0-9a-f]{64})\b", entry.findtext(ATOM + "content", ""))
        found.append(Release(version, page, page.replace("/releases/tag/", "/releases/download/") + "/" + SETUP,
                             digest=noted[1] if noted else "", test="-" in version))
    return found


def listed() -> list[Release]:
    """Последние сборки на GitHub, тестовые тоже. Старых, с прежними номерами, здесь нет."""
    try:
        with _open(RELEASES) as reply:
            return [read(item) for item in json.load(reply) if not item.get("draft") and not OLD.fullmatch(str(item.get("tag_name", "")))]
    except (OSError, http.client.HTTPException) as error:
        # Программам GitHub отвечает 60 раз в час на один адрес, а за одним VPN сидят сотни людей.
        # У ленты для читателей такого предела нет
        LOG.info("GitHub не дал список сборок (%s), читаю ленту", error)
    with _open(FEED) as reply:
        return read_feed(reply.read())


def newest(current: str = __version__) -> Release:
    """Самая свежая сборка новее нашей или пустая."""
    testing = "-" in current  # тестовые версии предлагаем только тем, кто уже на тестовой
    fit = [one for one in listed() if (testing or not one.test) and re.match(r"\d+\.\d+", one.version)]
    best = max(fit, key=lambda one: version_key(one.version), default=Release())
    if not best.version or version_key(best.version) <= version_key(current):
        return Release()
    if best.digest and not best.size:
        with _open(best.url, method="HEAD") as reply:
            best = replace(best, size=int(reply.headers.get("Content-Length") or 0))
    return best


def folder() -> Path:
    """Здесь установщик не подменить: писать сюда могут только программы с правами администратора."""
    return paths.machine_dir() / "update"


def tidy() -> None:
    """Скачанный установщик после обновления не нужен."""
    shutil.rmtree(folder(), ignore_errors=True)


def fetch(release: Release, tell: Callable[[int], None]) -> Path:
    """Скачивает установщик и сверяет с отпечатком. Оборвалась связь: продолжает с того же места.

    tell получает проценты."""
    tidy()
    folder().mkdir(parents=True)
    part, setup = folder() / "part", folder() / SETUP
    seen, have, fails, told = hashlib.sha256(), 0, 0, -1
    with open(part, "wb") as file:
        while have < release.size:
            before = have
            try:
                with _open(release.url, have) as reply:
                    if have and reply.status != 206:  # сервер не умеет продолжать, начинаем сначала
                        file.seek(0)
                        file.truncate()
                        seen, have = hashlib.sha256(), 0
                    while block := reply.read(CHUNK):
                        file.write(block)
                        seen.update(block)
                        have += len(block)
                        if have > release.size:
                            raise ValueError(tr("update_broken"))
                        if (now := 100 * have // release.size) != told:
                            told = now
                            tell(now)
                if have < release.size:
                    raise ConnectionError(tr("update_fail"))
            except (OSError, http.client.HTTPException) as error:
                fails = 1 if have > before else fails + 1
                LOG.warning("Скачивание прервалось на %d из %d: %s", have, release.size, error)
                if fails >= TRIES:
                    raise ConnectionError(tr("update_fail")) from error
                time.sleep(min(2 ** fails, 15))
    if seen.hexdigest() != release.digest:
        part.unlink(missing_ok=True)
        raise ValueError(tr("update_broken"))
    os.replace(part, setup)
    return setup


def install(setup: Path, quiet: bool = False) -> int:
    """Запускает установщик и ждёт его. Обычно не дожидается: он просит нас закрыться и сам откроет новую версию.

    quiet: совсем без окна. Посреди игры оно бы её свернуло."""
    desktop = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop" / "Nigimi.lnk"
    # автозапуск и ярлык оставляем как есть: человек мог убрать их уже после прошлой установки
    keep = {"autostart": autostart.enabled(), "desktopicon": desktop.exists()}
    tasks = ",".join(name if on else f"!{name}" for name, on in keep.items())
    clean = {name: value for name, value in os.environ.items() if not name.startswith("_PYI_")}
    return subprocess.Popen([str(setup), "/VERYSILENT" if quiet else "/SILENT", "/NORESTART", f"/MERGETASKS={tasks}", "/RELAUNCH=1"],
                            cwd=str(setup.parent), env=clean).wait()
