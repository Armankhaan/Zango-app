"""Verify the shipped AAB manifest and 64-bit ELF LOAD alignment (not a device test)."""
import argparse
import json
import struct
from zipfile import ZipFile


def read_varint(data, offset):
    value = shift = 0
    while True:
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, offset
        shift += 7


def manifest_attribute(data, name):
    label = name.encode()
    found = data.find(label)
    if found < 0:
        raise ValueError(f"Missing manifest attribute: {name}")
    offset = found + len(label)
    if data[offset] != 0x1A:
        raise ValueError(f"Missing raw manifest value: {name}")
    length, offset = read_varint(data, offset + 1)
    return data[offset:offset + length].decode()


def verify(path):
    with ZipFile(path) as bundle:
        manifest = bundle.read("base/manifest/AndroidManifest.xml")
        details = {name: manifest_attribute(manifest, name) for name in
                   ("package", "versionCode", "versionName", "targetSdkVersion")}
        if details["package"] != "com.zango.customer":
            raise ValueError("Unexpected app package")
        if int(details["targetSdkVersion"]) < 36:
            raise ValueError("Android target API is below 36")
        if int(details["versionCode"]) <= 7:
            raise ValueError("Version code must exceed the uploaded version 7")
        checked = 0
        failures = []
        for name in bundle.namelist():
            if not name.endswith(".so") or not any(
                f"/lib/{abi}/" in name for abi in ("arm64-v8a", "x86_64")
            ):
                continue
            data = bundle.read(name)
            if data[:4] != b"\x7fELF" or data[4:6] != b"\x02\x01":
                raise ValueError(f"Unexpected 64-bit ELF format: {name}")
            checked += 1
            offset = struct.unpack_from("<Q", data, 32)[0]
            entry_size, count = struct.unpack_from("<HH", data, 54)
            for index in range(count):
                header = offset + index * entry_size
                kind = struct.unpack_from("<I", data, header)[0]
                alignment = struct.unpack_from("<Q", data, header + 48)[0]
                if kind == 1 and alignment < 16384:
                    failures.append(name)
                    break
        print(json.dumps({"manifest": details, "native_libraries_checked": checked,
                          "unaligned_libraries": failures}, indent=2))
        if failures or not checked:
            raise ValueError("64-bit native library alignment verification failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle")
    verify(parser.parse_args().bundle)
