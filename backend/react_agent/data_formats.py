"""Readers shared by the upload checks and the isolated analysis tools."""

from math import prod
from pathlib import Path
from zipfile import ZipFile

import numpy as np

MIB = 1024 * 1024
MAX_UPLOAD_FILES = 10
MAX_TEXT_UPLOAD = 10 * MIB
MAX_BINARY_UPLOAD = 256 * MIB
MAX_UPLOAD = 600 * MIB
TEXT_SUFFIXES = {".csv", ".json"}
NUMPY_SUFFIXES = {".npy", ".npz"}
NETCDF_SUFFIXES = {".nc", ".nc4"}
UPLOAD_SUFFIXES = TEXT_SUFFIXES | NUMPY_SUFFIXES | NETCDF_SUFFIXES


class UploadTooLarge(ValueError):
    pass


def upload_suffix(name):
    if (not name or len(name) > 160 or Path(name).name != name
            or any(ord(char) < 32 or char in "/\\" for char in name)):
        raise ValueError("上传文件名须为普通文件名。")
    suffix = Path(name).suffix.lower()
    if suffix not in UPLOAD_SUFFIXES:
        raise ValueError("支持上传 CSV、JSON、NC、NC4、NPY 和 NPZ 文件。")
    return suffix


def validate_upload_sizes(files):
    if len(files) > MAX_UPLOAD_FILES:
        raise UploadTooLarge("每次最多上传 10 份文件。")
    text = total = 0
    for name, size in files:
        if upload_suffix(name) in TEXT_SUFFIXES:
            text += size
        elif size > MAX_BINARY_UPLOAD:
            raise UploadTooLarge(f"{name} 超过单份 256 MiB 上限。")
        total += size
    if text > MAX_TEXT_UPLOAD:
        raise UploadTooLarge("CSV 和 JSON 文件合计不得超过 10 MiB。")
    if total > MAX_UPLOAD:
        raise UploadTooLarge("上传文件合计不得超过 600 MiB。")


def array_metadata(stream, size):
    version = np.lib.format.read_magic(stream)
    if version == (1, 0):
        shape, fortran, dtype = np.lib.format.read_array_header_1_0(stream)
    elif version == (2, 0):
        shape, fortran, dtype = np.lib.format.read_array_header_2_0(stream)
    elif version == (3, 0):
        # NPY 3.0 uses UTF-8 headers. NumPy's public versioned readers cover 1.0 and 2.0.
        from numpy.lib import format as np_format
        reader = getattr(np_format, "_read_array_header", None)
        if reader is None:
            from numpy.lib._format_impl import _read_array_header as reader
        shape, fortran, dtype = reader(stream, version)
    else:
        raise ValueError("无法识别 NPY 版本。")
    if dtype.hasobject:
        raise ValueError("不支持需要 pickle 的 NumPy 对象数组。")
    if any(length < 0 for length in shape) or prod(shape) * dtype.itemsize != size - stream.tell():
        raise ValueError("NumPy 数组的形状与文件数据长度不符。")
    return {"shape": list(shape), "dtype": str(dtype)[:100], "ndim": len(shape)}


def numpy_metadata(path, suffix, *, verify=False):
    if suffix == ".npy":
        with path.open("rb") as stream:
            return array_metadata(stream, path.stat().st_size)
    with ZipFile(path) as archive:
        members = archive.infolist()
        if sum(member.file_size for member in members) > MAX_UPLOAD:
            raise UploadTooLarge("NPZ 展开后不得超过 600 MiB。")
        if not members or len(members) > 512:
            raise ValueError("NPZ 须包含 1 至 512 个数组。")
        arrays = {}
        for member in members:
            name = member.filename
            key = name[:-4]
            if (not name.endswith(".npy") or not key or len(key) > 160
                    or "/" in name or "\\" in name or key in arrays):
                raise ValueError("NPZ 须包含名称唯一的普通 NPY 成员。")
            with archive.open(member) as stream:
                arrays[key] = array_metadata(stream, member.file_size)
        if verify and archive.testzip() is not None:
            raise ValueError("NPZ 内有损坏的数组。")
    return arrays


def netcdf_engine(path):
    import h5py

    with open(path, "rb") as stream:
        signature = stream.read(4)
    if signature in {b"CDF\x01", b"CDF\x02"}:
        return "scipy"
    if h5py.is_hdf5(path):
        return "h5netcdf"
    raise ValueError("无法识别 NetCDF 文件，仅支持 NetCDF-3 经典或 64 位偏移格式、NetCDF-4。")
