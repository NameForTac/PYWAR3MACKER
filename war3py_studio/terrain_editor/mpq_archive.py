"""纯 Python 魔兽争霸3 MPQ v1 档案读取器（支持 Hash/Block Table 与 zlib/bzip2 解压）。"""

from __future__ import annotations

import bz2
import struct
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def _make_mpq_crypt_table() -> List[int]:
    seed = 0x00100001
    table = [0] * 0x500
    for i in range(0x100):
        idx = i
        for _ in range(5):
            seed = (seed * 125 + 3) % 0x2AAAAB
            t1 = (seed & 0xFFFF) << 16
            seed = (seed * 125 + 3) % 0x2AAAAB
            t2 = seed & 0xFFFF
            table[idx] = t1 | t2
            idx += 0x100
    return table


_MPQ_CRYPT = _make_mpq_crypt_table()


def _mpq_hash(name: str, htype: int) -> int:
    s1, s2 = 0x7FED7FED, 0xEEEEEEEE
    for ch in name.upper().encode("ascii", errors="ignore"):
        val = _MPQ_CRYPT[(htype << 8) + ch]
        s1 = (val ^ (s1 + s2)) & 0xFFFFFFFF
        s2 = (ch + s1 + s2 + (s2 << 5) + 3) & 0xFFFFFFFF
    return s1


def _mpq_decrypt(data: bytes, key: int) -> bytes:
    n = len(data) // 4
    if n == 0:
        return data
    s2 = 0xEEEEEEEE
    vals = struct.unpack_from(f"<{n}I", data, 0)
    out = [0] * n
    for i, v in enumerate(vals):
        s2 = (s2 + _MPQ_CRYPT[0x400 + (key & 0xFF)]) & 0xFFFFFFFF
        v = (v ^ (key + s2)) & 0xFFFFFFFF
        key = (((~key << 21) + 0x11111111) | (key >> 11)) & 0xFFFFFFFF
        s2 = (v + s2 + (s2 << 5) + 3) & 0xFFFFFFFF
        out[i] = v
    res = struct.pack(f"<{n}I", *out)
    rem = len(data) - n * 4
    return res + data[-rem:] if rem else res


class MpqArchive:
    """轻量只读 MPQ v1 档案，首次打开时缓存 Hash/Block 表，后续 O(1) 提取文件。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._valid = False
        self._sec_size = 4096
        self._ht_cnt = 0
        self._bt_cnt = 0
        self._ht_raw = b""
        self._bt_raw = b""
        self._load_tables()

    def _load_tables(self) -> None:
        try:
            with open(self.path, "rb") as f:
                hdr = f.read(32)
                if len(hdr) < 32:
                    return
                magic, _hsz, _asz, _ver, sec_shift, ht_off, bt_off, ht_cnt, bt_cnt = struct.unpack(
                    "<4sIIHHIIII", hdr
                )
                if magic != b"MPQ\x1a" or ht_cnt == 0 or bt_cnt == 0:
                    return
                f.seek(ht_off)
                ht_raw = _mpq_decrypt(f.read(ht_cnt * 16), _mpq_hash("(hash table)", 3))
                f.seek(bt_off)
                bt_raw = _mpq_decrypt(f.read(bt_cnt * 16), _mpq_hash("(block table)", 3))
                self._sec_size = 512 << sec_shift
                self._ht_cnt = ht_cnt
                self._bt_cnt = bt_cnt
                self._ht_raw = ht_raw
                self._bt_raw = bt_raw
                self._valid = True
        except Exception:
            self._valid = False

    def read_file(self, filename: str) -> Optional[bytes]:
        if not self._valid:
            return None
        fname = filename.replace("/", "\\").lstrip("\\")
        h0 = _mpq_hash(fname, 0) % self._ht_cnt
        ha = _mpq_hash(fname, 1)
        hb = _mpq_hash(fname, 2)
        bidx = None
        for i in range(self._ht_cnt):
            slot = (h0 + i) % self._ht_cnt
            a, b, _loc, _plat, blk = struct.unpack_from("<IIHHI", self._ht_raw, slot * 16)
            if blk == 0xFFFFFFFF:
                break
            if a == ha and b == hb and blk < self._bt_cnt:
                bidx = blk
                break
        if bidx is None:
            return None

        boff, csize, fsize, flags = struct.unpack_from("<IIII", self._bt_raw, bidx * 16)
        if fsize == 0 or csize == 0:
            return b""
        try:
            with open(self.path, "rb") as f:
                f.seek(boff)
                raw = f.read(csize)
        except Exception:
            return None

        is_compressed = bool(flags & 0x00000200)
        is_imploded = bool(flags & 0x00000100)
        is_encrypted = bool(flags & 0x00010000)
        is_fix_key = bool(flags & 0x00020000)
        is_single = bool(flags & 0x01000000)

        base_key = _mpq_hash(fname.rsplit("\\", 1)[-1], 3)
        if is_fix_key:
            base_key = (base_key + boff) ^ fsize

        if not is_compressed and not is_imploded:
            data = _mpq_decrypt(raw, base_key) if is_encrypted else raw
            return data[:fsize]

        if is_single:
            data = _mpq_decrypt(raw, base_key) if is_encrypted else raw
            if len(data) == fsize:
                return data
            return self._decompress_sector(data)

        nsec = (fsize + self._sec_size - 1) // self._sec_size
        offs_len = (nsec + 1) * 4
        if len(raw) < offs_len:
            return None
        offs_raw = raw[:offs_len]
        if is_encrypted:
            offs_raw = _mpq_decrypt(offs_raw, (base_key - 1) & 0xFFFFFFFF)
        offs = struct.unpack(f"<{nsec + 1}I", offs_raw)

        out = bytearray()
        for si in range(nsec):
            s0, s1 = offs[si], offs[si + 1]
            if s1 > len(raw) or s1 < s0:
                return None
            s_raw = raw[s0:s1]
            if is_encrypted:
                s_raw = _mpq_decrypt(s_raw, (base_key + si) & 0xFFFFFFFF)
            expect = min(self._sec_size, fsize - len(out))
            if len(s_raw) == expect:
                out.extend(s_raw)
            else:
                dec = self._decompress_sector(s_raw)
                if dec is None:
                    return None
                out.extend(dec)
        return bytes(out[:fsize])

    @staticmethod
    def _decompress_sector(s_raw: bytes) -> Optional[bytes]:
        if not s_raw:
            return b""
        comp = s_raw[0]
        body = s_raw[1:]
        try:
            if comp == 0x02:
                return zlib.decompress(body)
            if comp == 0x10:
                return bz2.decompress(body)
        except Exception:
            return None
        return None


