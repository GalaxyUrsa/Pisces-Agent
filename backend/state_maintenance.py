"""Offline maintenance of one workbench state directory."""

import argparse
from contextlib import closing, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from backend.paths import WORKBENCH_DATA_DIR


@contextmanager
def state_lock(directory):
    directory = directory.resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(directory / ".workbench.lock", os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("该工作台目录正由另一个服务或维护命令使用。") from error
        yield


def blob_references(database):
    refs = set()
    for (serialized,) in database.execute("SELECT state FROM tasks"):
        state = json.loads(serialized)
        records = [*state.get("uploads", {}).values(), *state.get("artifacts", [])]
        observations = [*state.get("outputs", []), state.get("observation"),
                        *(step.get("observation") for step in state.get("steps", []))]
        for observation in observations:
            records.extend((observation or {}).get("result", {}).get("artifacts", []))
        for record in records:
            digest = record.get("blob", "")
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("任务记录含无效文件引用。")
            refs.add(digest)
    return refs


def open_snapshot(directory):
    path = directory.resolve() / "conversations.sqlite3"
    return closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))


def cleanup(directory, *, apply=False):
    with state_lock(directory), open_snapshot(directory) as database:
        refs = blob_references(database)
        files = directory / "files"
        if any(not (files / ref).is_file() or (files / ref).is_symlink() for ref in refs):
            raise ValueError("部分已引用文件缺失，停止清理。")
        orphaned = sorted(path for path in files.iterdir() if re.fullmatch(r"[0-9a-f]{64}", path.name)
                          and path.name not in refs and path.is_file() and not path.is_symlink())
        result = {"files": len(orphaned), "bytes": sum(path.stat().st_size for path in orphaned), "applied": apply}
        if apply:
            for path in orphaned:
                path.unlink()
        return result


def copy_snapshot(source, destination):
    source, destination = source.resolve(), destination.resolve()
    if destination == source or destination.is_relative_to(source):
        raise ValueError("目标目录须位于源目录之外。")
    if destination.exists():
        raise FileExistsError("目标目录已经存在，请指定一个新目录。")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with state_lock(source), open_snapshot(source) as database, TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "snapshot"
        (stage / "files").mkdir(parents=True, mode=0o700)
        if database.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("源数据库完整性校验失败。")
        refs = blob_references(database)
        with closing(sqlite3.connect(stage / "conversations.sqlite3")) as output:
            database.backup(output)
        for digest in sorted(refs):
            path = source / "files" / digest
            if path.is_symlink() or not path.is_file():
                raise ValueError("已引用文件缺失或格式异常。")
            copied = stage / "files" / digest
            shutil.copyfile(path, copied)
            with copied.open("rb") as handle:
                if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
                    raise ValueError("已引用文件校验失败。")
            copied.chmod(0o600)
        stage.chmod(0o700)
        (stage / "conversations.sqlite3").chmod(0o600)
        if destination.exists():
            raise FileExistsError("目标目录已经存在，请指定一个新目录。")
        stage.rename(destination)
        return {"files": len(refs), "destination": str(destination)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path(os.getenv("PISCES_REACT_STATE", WORKBENCH_DATA_DIR)))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("clean").add_argument("--apply", action="store_true")
    commands.add_parser("backup").add_argument("destination", type=Path)
    commands.add_parser("restore").add_argument("backup", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "clean":
            result = cleanup(args.state, apply=args.apply)
        elif args.command == "backup":
            result = copy_snapshot(args.state, args.destination)
        else:
            result = copy_snapshot(args.backup, args.state)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
