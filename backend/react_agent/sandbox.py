"""Local macOS task runner. Seatbelt is the isolation boundary."""

from __future__ import annotations

import csv
import io
import json
import os
import resource
import runpy
import selectors
import signal
import stat
import subprocess
import sys
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic

if __name__ != '__main__':
    from backend.paths import BASEMAP_PATH

    from .capabilities import ToolError
    from .data_formats import validate_upload_sizes
    from .local_inputs import LocalInput, file_info


MAX_CODE = 8192
MAX_INPUT = 64 * 1024
MAX_FILES = 5
MAX_ARTIFACTS = 20 * 1024 * 1024
MAX_LOG = 32 * 1024
TIMEOUT = 20
CPU_SECONDS = 15
MIME_TYPES = {"png": "image/png", "csv": "text/csv", "json": "application/json"}
WORKER = Path(__file__).resolve()
BASEMAP_HELPER = WORKER.with_name("basemap.py")
OCEAN_RULES = WORKER.with_name("event_rules.py")
SEATBELT = Path("/usr/bin/sandbox-exec")


def installed_basemap():
    if BASEMAP_PATH.is_file() and BASEMAP_PATH.resolve() == BASEMAP_PATH:
        return BASEMAP_PATH
    return None


def validate_uploads(uploads: dict[str, bytes]) -> None:
    validate_upload_sizes([(name, len(data)) for name, data in uploads.items()])


def profile(root: Path, local_paths: tuple[Path, ...] = ()) -> str:
    executable = Path(sys.executable)
    executable_real = executable.resolve()
    runtime_paths = [Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()]
    mapped_dirs = [*runtime_paths, Path("/System/Library"), Path("/usr/lib")]
    read_dirs = [root, *mapped_dirs, Path("/usr/share")]
    links = set()
    pending = [executable, *executable.parents]
    while pending:
        path = pending.pop()
        if path not in links and path.is_symlink():
            links.add(path)
            target = Path(os.path.abspath(path.parent / path.readlink()))
            pending.extend([target, *target.parents])
    read_files = [WORKER, executable, executable_real, *sorted(links), Path("/"), Path("/dev/null"), Path("/dev/urandom"),
                  Path("/private/etc/localtime"), *local_paths]
    metadata = {parent for path in [*read_dirs, *read_files] for parent in path.parents}

    def rules(kind, paths):
        return " ".join(f"({kind} {json.dumps(str(path), ensure_ascii=False)})" for path in paths)

    return "\n".join([
        "(version 1)", "(deny default)",
        f"(allow process-exec {rules('literal', [executable, executable_real])})",
        "(allow sysctl-read)",
        f"(allow file-read-metadata {rules('literal', sorted(metadata))})",
        f"(allow file-read* {rules('subpath', read_dirs)} {rules('literal', read_files)})",
        f"(allow file-map-executable {rules('subpath', mapped_dirs)} {rules('literal', [executable_real])})",
        f"(allow file-write* {rules('subpath', [root / 'output', root / 'scratch'])})",
    ])


def output_limits(root: Path, byte_limit: int) -> None:
    total = count = 0
    for folder in ("output", "scratch"):
        for _, subdirs, files, directory_fd in os.fwalk(root / folder, follow_symlinks=False):
            count += len(subdirs) + len(files)
            if count > 128:
                raise ToolError("临时文件数量超限。", "OUTPUT_LIMIT")
            for name in files:
                try:
                    info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
                    if total > byte_limit + (4 * 1024 * 1024):
                        raise ToolError("沙箱写入总量超限。", "OUTPUT_LIMIT")


def execute(
    root: Path, payload: bytes, byte_limit: int, timeout: float, local_paths: tuple[Path, ...],
) -> tuple[int, dict]:
    command = [
        str(SEATBELT), "-p", profile(root, local_paths), sys.executable, "-I", "-B", str(WORKER), "--worker",
    ]
    environment = {
        "HOME": str(root / "scratch"), "TMPDIR": str(root / "scratch"),
        "MPLCONFIGDIR": str(root / "scratch"), "MPLBACKEND": "Agg",
        "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1",
        "LC_ALL": "en_US.UTF-8", "PATH": "",
    }
    logs = {"stdout": bytearray(), "stderr": bytearray()}
    deadline = monotonic() + timeout
    with TemporaryFile() as source:
        source.write(payload)
        source.seek(0)
        try:
            proc = subprocess.Popen(
                command, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                cwd=root, env=environment, start_new_session=True, close_fds=True,
            )
        except OSError:
            raise ToolError("无法启动 macOS 隔离执行环境。", "PYTHON_UNAVAILABLE") from None
        with proc, selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ, "stdout")
            selector.register(proc.stderr, selectors.EVENT_READ, "stderr")
            try:
                while selector.get_map() or proc.poll() is None:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise ToolError(f"Python 执行超过 {timeout:g} 秒。", "PYTHON_TIMEOUT")
                    output_limits(root, byte_limit)
                    for event, _ in selector.select(min(0.1, remaining)):
                        chunk = os.read(event.fd, 4096)
                        if not chunk:
                            selector.unregister(event.fileobj)
                            continue
                        if sum(map(len, logs.values())) + len(chunk) > MAX_LOG:
                            raise ToolError("Python 运行日志超过 32 KiB。", "OUTPUT_LIMIT")
                        logs[event.data].extend(chunk)
                status = proc.wait()
            finally:
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
    return status, {key: val.decode("utf-8", errors="replace") for key, val in logs.items()}


def check_file(kind: str, data: bytes) -> None:
    if kind == "png":
        from PIL import Image
        with Image.open(io.BytesIO(data)) as image:
            if image.format != "PNG" or image.width * image.height > 20_000_000:
                raise ValueError("PNG 格式不匹配或像素过多。")
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            image.load()
    elif kind == "json":
        json.loads(data.decode("utf-8-sig"), parse_constant=reject_json_constant)
    else:
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if not next(reader, None):
            raise ValueError("CSV 缺少首行。")
        for _ in reader:
            pass


def reject_json_constant(value):
    raise ValueError(f"JSON 不能包含 {value}。")


def collect_outputs(directory: Path, file_limit: int, byte_limit: int) -> list[dict]:
    if not directory.is_dir() or directory.is_symlink():
        raise ToolError("输出目录必须保留为普通目录。", "INVALID_ARTIFACT")
    accepted = []
    total = 0
    for path in sorted(directory.iterdir()):
        info = path.lstat()
        kind = path.suffix.lower().lstrip(".")
        if (
            not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or kind not in MIME_TYPES
            or len(path.name) > 160 or any(ord(char) < 32 for char in path.name)
        ):
            raise ToolError("输出目录只接受普通 PNG、CSV 或 JSON 文件。", "INVALID_ARTIFACT")
        total += info.st_size
        if total > byte_limit or len(accepted) >= file_limit:
            raise ToolError("任务产物数量或大小超限。", "OUTPUT_LIMIT")
        try:
            data = path.read_bytes()
            check_file(kind, data)
        except (OSError, ValueError, csv.Error, SyntaxError, RecursionError) as error:
            raise ToolError(f"文件 {path.name} 校验失败：{str(error)[:200]}", "INVALID_ARTIFACT") from None
        accepted.append({"name": path.name, "kind": kind, "mime": MIME_TYPES[kind], "size": len(data), "data": data})
    return accepted


def run_python(
    code: str, input_data, *, uploads: dict[str, bytes] | None = None,
    local_files: dict[str, LocalInput] | None = None,
    references: dict[str, tuple[str, LocalInput | bytes]] | None = None,
    file_limit: int = MAX_FILES, byte_limit: int = MAX_ARTIFACTS, timeout: float = TIMEOUT,
    code_limit: int = MAX_CODE, cpu_seconds: int = CPU_SECONDS,
    ocean_rules: bool = False,
) -> dict:
    if sys.platform != "darwin" or not SEATBELT.is_file():
        raise ToolError("当前系统没有可用的 macOS 隔离执行环境。", "PYTHON_UNAVAILABLE")
    uploads = uploads or {}
    def authorized_path(name, authorized):
        path = Path(authorized["path"])
        try:
            current = file_info(path)
            if path.resolve(strict=True) != path or any(current[key] != authorized[key] for key in ("device", "inode")):
                raise ValueError("文件已被替换。")
        except (OSError, RuntimeError, ValueError):
            raise ToolError(f"本地文件 {name} 已变更或不可读，请重新指定路径。", "LOCAL_INPUT_CHANGED") from None
        return str(path)

    local_paths = {name: authorized_path(name, file) for name, file in (local_files or {}).items()}
    references = references or {}
    ref_paths = {
        ref: authorized_path(name, file) for ref, (name, file) in references.items()
        if not isinstance(file, bytes)
    }
    if sum(len(file) for _, file in references.values() if isinstance(file, bytes)) > MAX_ARTIFACTS:
        raise ToolError("所选历史文件合计不得超过 20 MiB。", "INPUT_LIMIT")
    try:
        validate_uploads(uploads)
        payload = {"code": code, "input_data": input_data, "files": list(uploads), "local_files": local_paths,
                   "cpu_seconds": cpu_seconds, "ocean_rules": ocean_rules}
        inline = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ToolError("Python 输入须为有效 JSON 和受支持的上传文件。", "INVALID_ARGUMENTS") from None
    if len(code) > code_limit or len(inline) > MAX_INPUT:
        raise ToolError("代码或内联输入超限。", "INPUT_LIMIT")

    with TemporaryDirectory(prefix="pisces-react-") as work:
        root = Path(work).resolve()
        for name in ("input", "output", "scratch"):
            (root / name).mkdir(mode=0o700)
        for name, data in uploads.items():
            (root / "input" / name).write_bytes(data)
        reference_dir = root / "input" / "references"
        reference_dir.mkdir(mode=0o700)
        sandbox_refs = dict(ref_paths)
        for index, (ref, (name, file)) in enumerate(references.items()):
            if isinstance(file, bytes):
                destination = reference_dir / f"{index}{Path(name).suffix}"
                destination.write_bytes(file)
                sandbox_refs[ref] = str(destination)
        payload["input_refs"] = sandbox_refs
        # Authorize just the installed basemap and its renderer.
        land = installed_basemap()
        payload["basemap_path"] = str(land) if land else None
        readable = (*map(Path, local_paths.values()), *map(Path, ref_paths.values()), BASEMAP_HELPER)
        if land:
            readable += (land,)
        if ocean_rules:
            readable += (OCEAN_RULES,)
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
        status, logs = execute(root, encoded, byte_limit, timeout, readable)
        if status:
            if status == -signal.SIGXCPU:
                raise ToolError("Python 超出 CPU 时间限制。", "PYTHON_TIMEOUT")
            unavailable = logs["stderr"].lstrip().startswith("sandbox-exec:")
            details = {"exit_status": status, **logs}
            raise ToolError(logs["stderr"].strip()[-1000:] or "Python 执行失败。",
                            "PYTHON_UNAVAILABLE" if unavailable else "PYTHON_FAILED", details)
        return {"exit_status": 0, **logs, "artifacts": collect_outputs(root / "output", file_limit, byte_limit)}


def worker() -> None:
    request = json.load(sys.stdin)
    cpu_seconds = request["cpu_seconds"]
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_ARTIFACTS, MAX_ARTIFACTS))
    root = Path.cwd()
    basemap = runpy.run_path(str(BASEMAP_HELPER))
    land = Path(request["basemap_path"]) if request["basemap_path"] else None
    # Matplotlib reads this only when the task imports it. Each font family can supply missing glyphs.
    (root / "scratch" / "matplotlibrc").write_text(
        "font.family: sans-serif, Hiragino Sans GB, Heiti SC\n", encoding="utf-8",
    )
    namespace = {
        "__name__": "__main__",
        "input_data": request["input_data"],
        "input_refs": {ref: Path(path) for ref, path in request["input_refs"].items()},
        "input_files": {
            **{name: root / "input" / name for name in request["files"]},
            **{name: Path(path) for name, path in request["local_files"].items()},
        },
        "output_dir": root / "output",
        "draw_basemap": partial(basemap["draw_basemap"], path=land),
        "map_longitudes": basemap["map_longitudes"],
        "plot_map_track": basemap["plot_map_track"],
    }
    if request.get("ocean_rules"):
        shared = runpy.run_path(str(OCEAN_RULES))
        namespace.update({name: shared[name] for name in (
            "THRESHOLD_OPERATORS", "sampling_interval", "mark_events", "time_windows",
        )})
    exec(compile(request["code"], "<task>", "exec"), namespace)


if __name__ == "__main__":
    if sys.argv[1:] == ["--worker"]:
        worker()
