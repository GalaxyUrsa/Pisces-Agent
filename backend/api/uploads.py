"""Bound multipart task requests and stage uploads before committing a task."""

import hashlib
from pathlib import Path
from struct import error as StructError
from zipfile import BadZipFile
from zlib import error as CompressionError

from fastapi import HTTPException, Request, UploadFile
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.react_agent.capabilities import ToolError
from backend.react_agent.data_formats import (
    MAX_BINARY_UPLOAD, MAX_UPLOAD_FILES, MAX_TEXT_UPLOAD, MAX_UPLOAD, MIB,
    NETCDF_SUFFIXES, NUMPY_SUFFIXES, TEXT_SUFFIXES, UploadTooLarge, numpy_metadata, upload_suffix,
)
from backend.react_agent.local_inputs import file_info
from backend.react_agent.sandbox import run_python


class BoundedUploadRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        body_limit = MAX_UPLOAD + 4 * MIB

        async def bounded(request: Request):
            received = 0
            message = "任务请求过大，上传文件合计不得超过 600 MiB。"
            content_length = request.headers.get("content-length", "")
            if content_length.isdecimal() and int(content_length) > body_limit:
                raise HTTPException(413, message)

            async def receive():
                nonlocal received
                part = await request.receive()
                received += len(part.get("body", b""))
                if received > body_limit:
                    raise HTTPException(413, message)
                return part

            bounded_request = Request(request.scope, receive)
            if request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
                try:
                    async with bounded_request.form(max_files=MAX_UPLOAD_FILES, max_fields=8):
                        return await handler(bounded_request)
                except StarletteHTTPException as error:
                    if error.status_code == 400 and str(error.detail).startswith("Too many files."):
                        raise HTTPException(413, "每次最多上传 10 份文件。") from error
                    raise
            return await handler(bounded_request)

        return bounded


def stage_uploads(files: list[UploadFile], directory: Path):
    if len(files) > MAX_UPLOAD_FILES:
        raise UploadTooLarge("每次最多上传 10 份文件。")
    records, staged, netcdf = {}, {}, {}
    total = text = 0
    for index, file in enumerate(files):
        name = file.filename
        suffix = upload_suffix(name)
        if name in records:
            raise ValueError("上传文件名不能重复。")
        is_text = suffix in TEXT_SUFFIXES
        remaining = min(MAX_UPLOAD - total, MAX_TEXT_UPLOAD - text if is_text else MAX_BINARY_UPLOAD)
        path = directory / f"{index}{suffix}"
        size = 0
        digest = hashlib.sha256()
        with path.open("wb") as output:
            while chunk := file.file.read(MIB):
                size += len(chunk)
                if size > remaining:
                    if total + size > MAX_UPLOAD:
                        raise UploadTooLarge("上传文件合计不得超过 600 MiB。")
                    if is_text:
                        raise UploadTooLarge("CSV 和 JSON 文件合计不得超过 10 MiB。")
                    raise UploadTooLarge(f"{name} 超过单份 256 MiB 上限。")
                digest.update(chunk)
                output.write(chunk)
        total += size
        text += size if is_text else 0
        if suffix in NUMPY_SUFFIXES:
            try:
                numpy_metadata(path, suffix, verify=True)
            except UploadTooLarge:
                raise
            except (OSError, ValueError, BadZipFile, RuntimeError, EOFError, StructError, CompressionError) as error:
                raise ValueError(f"{name} 不是可读取的 NumPy 文件。{error}") from error
        if suffix in NETCDF_SUFFIXES:
            netcdf[name] = file_info(path)
        blob = digest.hexdigest()
        records[name] = {"blob": blob, "size": size}
        staged.setdefault(blob, path)
    if netcdf:
        validate_netcdf(netcdf)
    return records, staged


def validate_netcdf(files):
    source = Path(__file__).resolve().parents[1] / "react_agent" / "data_formats.py"
    code = source.read_text(encoding="utf-8") + """
import xarray as xr

for name, path in input_files.items():
    try:
        with xr.open_dataset(path, engine=netcdf_engine(path), decode_cf=False) as dataset:
            if not dataset.variables:
                raise ValueError("文件没有可读取的变量。")
    except Exception as error:
        raise ValueError(f"{name} 不是可读取的 NetCDF 文件。{error}") from None
"""
    try:
        run_python(code, None, local_files=files, file_limit=0)
    except ToolError as error:
        if error.code == "PYTHON_UNAVAILABLE":
            raise HTTPException(503, str(error)) from error
        raise ValueError(str(error).splitlines()[-1]) from error
