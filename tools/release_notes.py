#!/usr/bin/env python3
"""Заголовок и текст релиза для автоматического выпуска (с 5.0).

Правило проекта: код в `main` без релиза ломает `install.sh --versions` —
установщик берёт список версий из релизов GitHub. Раньше тег и релиз
ставились руками после слияния, и 4.6.5 с 4.7.3.2 так и ушли без них.
Теперь это делает `.github/workflows/release.yml`, а здесь — то, что
ему нужно знать:

* версия — из `radar/__init__.py`, единственного источника правды;
* текст — из `docs/releases/<версия>.md`, если он написан руками:
  первая строка `# …` становится заголовком релиза, остальное — телом;
* иначе — из верхней записи `RELEASES` в `radar/releases.py` (то же, что
  получает администрация после обновления), с HTML-разметкой бота, переведённой
  в Markdown.

Запуск:

    python3 tools/release_notes.py version
    python3 tools/release_notes.py title
    python3 tools/release_notes.py body
    python3 tools/release_notes.py newer v4.9.9.4 v4.9.9.3 ...
    python3 tools/release_notes.py pending $(git tag -l 'v*')
    python3 tools/release_notes.py title 5.5

`pending` печатает «версия коммит» для каждой версии из истории, у которой
ещё нет тега: так два выпуска, слитые одним PR, получают по релизу.

`newer` завершается с ошибкой, если текущая версия не больше самой
старшей из переданных: номер только растёт, и выпуск назад не должен
стать «последним» релизом.
"""

# --------------------------------------------------------------------------
# Система «Радар» — мониторинг городских угроз и аварий ЖКХ
# Автор: SecretHero · https://github.com/Chistovik92/radar
# Лицензия: GPL-3.0
# --------------------------------------------------------------------------

from __future__ import annotations

import ast
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def current_version(root: Path = ROOT) -> str:
    source = (root / "radar" / "__init__.py").read_text(encoding="utf-8")
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(
            getattr(target, "id", "") == "__version__" for target in node.targets
        ):
            return str(ast.literal_eval(node.value))
    raise SystemExit("radar/__init__.py: не найден __version__")


def release_items(version: str, root: Path = ROOT) -> list[str]:
    """Пункты записи `RELEASES` для версии. Разбор через ast: импорт
    модуля тянет за собой aiogram, а выпуск должен работать на голом Python."""
    for name in ("radar/releases.py", "main.py"):
        path = root / name
        if not path.exists():
            continue
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            targets = node.targets if isinstance(node, ast.Assign) else (
                [node.target] if isinstance(node, ast.AnnAssign) else [])
            if not any(getattr(item, "id", "") == "RELEASES" for item in targets):
                continue
            for entry in ast.literal_eval(node.value):
                if entry and entry[0] == version:
                    return [str(item) for item in entry[1]]
    return []


def to_markdown(text: str) -> str:
    """HTML-разметка сообщений бота → Markdown релиза."""
    text = re.sub(r"</?(b|strong)>", "**", text)
    text = re.sub(r"</?(i|em)>", "_", text)
    text = re.sub(r"</?code>", "`", text)
    text = re.sub(r'<a href="([^"]+)">(.*?)</a>', r"[\2](\1)", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html.unescape(text)


def notes(version: str, root: Path = ROOT) -> tuple[str, str]:
    """(заголовок, тело) релиза."""
    written = root / "docs" / "releases" / f"{version}.md"
    if written.exists():
        lines = written.read_text(encoding="utf-8").strip().splitlines()
        if lines and lines[0].startswith("# "):
            return lines[0][2:].strip(), "\n".join(lines[1:]).strip() + "\n"
        return f"v{version}", "\n".join(lines).strip() + "\n"

    items = release_items(version, root)
    if not items:
        raise SystemExit(
            f"Нет текста для v{version}: ни docs/releases/{version}.md, "
            f"ни записи в RELEASES")
    body = "\n".join(f"- {to_markdown(item)}" for item in items)
    return f"v{version}", body + "\n"


def parse(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.lstrip("v").split("."))


def is_newer(version: str, tags: list[str]) -> bool:
    """Больше ли версия каждого из тегов. Чужие теги (не vX.Y…) не в счёт."""
    known = []
    for tag in tags:
        try:
            known.append(parse(tag))
        except ValueError:
            continue
    return not known or parse(version) > max(known)


def _git(*args: str, root: Path = ROOT) -> str:
    import subprocess

    return subprocess.run(["git", *args], cwd=root, check=True,
                          capture_output=True, text=True).stdout


def version_at(sha: str, root: Path = ROOT) -> str:
    """Версия из radar/__init__.py на данном коммите. Пусто — не прочитана."""
    try:
        source = _git("show", f"{sha}:radar/__init__.py", root=root)
    except Exception:  # noqa: BLE001
        return ""
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(
            getattr(target, "id", "") == "__version__" for target in node.targets
        ):
            return str(ast.literal_eval(node.value))
    return ""


def released_tags() -> list[str] | None:
    """Теги, у которых уже есть релиз на GitHub. None — узнать нечем.

    Сверяться нужно с релизами, а не с тегами: тег без релиза (например,
    поставленный автором руками) установщик не видит, и такой версии
    для него нет.
    """
    import os
    import shutil
    import subprocess

    if not os.environ.get("GH_TOKEN") or shutil.which("gh") is None:
        return None
    try:
        result = subprocess.run(
            ["gh", "release", "list", "--limit", "200", "--json", "tagName",
             "--jq", ".[].tagName"],
            cwd=ROOT, check=True, capture_output=True, text=True)
    except Exception:  # noqa: BLE001
        return None
    return result.stdout.split()


def workflows_differ(sha: str, root: Path = ROOT) -> bool:
    """Отличаются ли .github/workflows на коммите от HEAD.

    Встроенный GITHUB_TOKEN не может создать ссылку (тег) на такой коммит:
    для GitHub это «изменение workflow», а права `workflows` у токена нет.
    Именно так в 5.6 упал выпуск v5.5 — HTTP 403 «Resource not accessible
    by integration».
    """
    import subprocess

    return subprocess.run(["git", "diff", "--quiet", sha, "HEAD", "--", ".github/workflows"],
                          cwd=root).returncode != 0


def pending(tags: list[str], root: Path = ROOT, depth: int = 300,
            released: list[str] | None = None) -> list[tuple[str, str]]:
    """Версии в истории HEAD без релиза: [(версия, коммит)].

    Нужна затем, чтобы два выпуска, слитые одним PR, получили по релизу
    каждый — и каждый на СВОЁМ коде. Коммит версии — самый новый коммит
    истории, где `__version__` равен ей: для последней это слияние, для
    предыдущей — её собственный коммит внутри ветки. Берутся только версии
    больше всех выпущенных: выпуск назад не должен стать «последним».
    Порядок — по возрастанию, последний в списке и есть текущий.

    `tags` — существующие теги, `released` — теги с релизом (если известны;
    иначе выпущенными считаются все теги). Версия с тегом, но без релиза,
    выпускается на своём теге. Версия без тега на коммите, где workflow
    отличается от HEAD, пропускается с подсказкой: тег туда токен workflow
    поставить не может (см. `workflows_differ`), а автор может — одной
    командой.
    """
    def numbers(items: list[str]) -> set[tuple[int, ...]]:
        found = set()
        for item in items:
            try:
                found.add(parse(item))
            except ValueError:
                continue
        return found

    done = numbers(released if released is not None else tags)
    tagged = {tag.lstrip("v"): tag for tag in tags}
    ceiling = max(done) if done else ()
    found: dict[str, str] = {}
    for sha in _git("rev-list", "--topo-order", f"--max-count={depth}", "HEAD",
                    root=root).split():
        version = version_at(sha, root)
        if not version or version in found:
            continue
        try:
            number = parse(version)
        except ValueError:
            continue
        if number in done or number <= ceiling:
            continue
        found[version] = sha

    result = []
    for version, sha in sorted(found.items(), key=lambda item: parse(item[0])):
        if version in tagged:
            sha = _git("rev-list", "-n", "1", tagged[version], root=root).strip() or sha
        elif workflows_differ(sha, root):
            print(f"v{version}: тег на {sha[:7]} встроенный токен поставить не может — "
                  f"workflow на этом коммите отличается от main. Один раз вручную: "
                  f"git tag v{version} {sha} && git push origin v{version} — "
                  f"релиз выйдет при следующем запуске Release.", file=sys.stderr)
            continue
        result.append((version, sha))
    return result


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    command, rest = argv[0], argv[1:]
    version = current_version()
    if command == "version":
        print(version)
    elif command == "title":
        print(notes(rest[0] if rest else version)[0])
    elif command == "body":
        sys.stdout.write(notes(rest[0] if rest else version)[1])
    elif command == "pending":
        for item, sha in pending(rest, released=released_tags()):
            print(item, sha)
    elif command == "newer":
        if not is_newer(version, rest):
            print(f"v{version} не больше уже выпущенных — номер только растёт",
                  file=sys.stderr)
            return 1
    else:
        print(f"Неизвестная команда: {command}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
