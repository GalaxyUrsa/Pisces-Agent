"""Resolve local files named by the user, before any model or tool call."""

import os
import re
import stat
from pathlib import Path
from typing import TypedDict


from backend.paths import DATASETS_DIR, PROJECT_ROOT
from .data_formats import UPLOAD_SUFFIXES
QUOTED = re.compile(r'`([^`\r\n]+)`|"([^"\r\n]+)"|\'([^\'\r\n]+)\'|“([^”\r\n]+)”|‘([^’\r\n]+)’')
UNQUOTED = re.compile(
    r"(?<![\w./:~%\\-])(?:/|~/|\./|\.\./|[\w.-]+/)"
    r"[^\s`'\"“”‘’<>|?*:\\\[\](),，。；;、：！？！（）]+?\.(?:nc4?|csv|json|npy|npz)"
    r"(?![A-Za-z0-9_./%\-])",
    re.IGNORECASE,
)
PATH_LINE = re.compile(r"^(?:/|~/|\./|\.\./|[\w.-]+/).+\.(?:nc4?|csv|json|npy|npz)$", re.IGNORECASE)


class LocalInput(TypedDict):
    path: str
    size: int
    device: int
    inode: int


def path_references(message: str) -> list[str]:
    references = []

    def add(candidate):
        candidate = candidate.strip()
        if "/" in candidate and "://" not in candidate and Path(candidate).suffix.lower() in UPLOAD_SUFFIXES:
            references.append(candidate)

    def quoted(match):
        add(next(value for value in match.groups() if value is not None))
        return " "

    for line in message.splitlines():
        line = QUOTED.sub(quoted, line).strip()
        matches = list(UNQUOTED.finditer(line))
        if (
            PATH_LINE.fullmatch(line) and not re.search(r"[，。；！？、]", line)
            and (not matches or (len(matches) == 1 and matches[0].start() > 0))
        ):
            add(line)
        else:
            for match in matches:
                add(match.group())
    return list(dict.fromkeys(references))


def file_info(path: Path) -> LocalInput:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("路径须指向普通文件。")
    if not os.access(path, os.R_OK):
        raise ValueError("文件不可读。")
    return {"path": str(path), "size": info.st_size, "device": info.st_dev, "inode": info.st_ino}


def resolve_local_path(path: Path) -> Path:
    relative = not path.is_absolute()
    if relative:
        path = PROJECT_ROOT / path
    # Old conversation text can still name the sample directory at its previous location.
    legacy_datasets = (PROJECT_ROOT / "ReAct_Agent" / "dataset", PROJECT_ROOT / "backend" / "dataset")
    if path.parent in legacy_datasets and not path.exists():
        path = DATASETS_DIR / path.name
    if path.is_symlink():
        raise ValueError("请提供符号链接指向的实际文件路径。")
    resolved = path.resolve(strict=True)
    if relative and not resolved.is_relative_to(PROJECT_ROOT):
        raise ValueError("相对路径须位于项目内，项目外文件请提供绝对路径。")
    return resolved


def user_files(
    message: str, *, existing: dict[str, LocalInput] | None = None, upload_names=(),
) -> tuple[dict[str, LocalInput], list[str]]:
    files = dict(existing or {})
    issues = []
    for reference in path_references(message):
        try:
            info = file_info(resolve_local_path(Path(reference).expanduser()))
        except FileNotFoundError:
            issues.append(f"{reference}：文件不存在。")
            continue
        except (OSError, RuntimeError, ValueError) as error:
            issues.append(f"{reference}：{error}")
            continue
        same_file = next((name for name, entry in files.items() if entry["path"] == info["path"]), None)
        if same_file:
            files[same_file] = info
            continue
        path = Path(info["path"])
        name = path.name
        index = 2
        while name in files or name in upload_names:
            name = f"{path.stem} ({index}){path.suffix}"
            index += 1
        files[name] = info
    return files, issues
