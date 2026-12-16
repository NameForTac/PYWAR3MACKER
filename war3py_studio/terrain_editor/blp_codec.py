"""纯 Python 魔兽争霸3 BLP1 纹理编解码器（支持 JPEG/Paletted BLP1 与 Pillow Image 互转）。"""

from __future__ import annotations

import io
import struct
from typing import List, Optional

import numpy as np
from PIL import Image


def decode_blp1(raw: bytes) -> Optional[Image.Image]:
    if len(raw) < 160 or raw[:4] != b"BLP1":
        try:
            return Image.open(io.BytesIO(raw)).convert("RGBA")
        except Exception:
            return None
    try:
        comp, _alpha_bits, w, h, _pt, _ps = struct.unpack_from("<IIIIII", raw, 4)
        mip_offs = struct.unpack_from("<16I", raw, 28)
        mip_lens = struct.unpack_from("<16I", raw, 92)
        if comp == 0:
            hdr_len = struct.unpack_from("<I", raw, 156)[0]
            jpg_hdr = raw[160 : 160 + hdr_len]
            mip0 = raw[mip_offs[0] : mip_offs[0] + mip_lens[0]]
            img = Image.open(io.BytesIO(jpg_hdr + mip0))
            if img.mode == "CMYK":
                # War3 BLP1 JPEG 为 4 分量 [B, G, R, A]，PIL(libjpeg) 读作 CMYK 时会按 Adobe 规则每通道取反 (255 - x)
                raw_arr = 255 - np.array(img, dtype=np.uint8)
                rgba = np.empty_like(raw_arr)
                rgba[:, :, 0] = raw_arr[:, :, 2]  # R
                rgba[:, :, 1] = raw_arr[:, :, 1]  # G
                rgba[:, :, 2] = raw_arr[:, :, 0]  # B
                rgba[:, :, 3] = raw_arr[:, :, 3] if _alpha_bits > 0 else 255
                return Image.fromarray(rgba, "RGBA")
            arr = np.array(img.convert("RGBA"), dtype=np.uint8)
            arr = arr[:, :, [2, 1, 0, 3]]
            if _alpha_bits == 0:
                arr[:, :, 3] = 255
            return Image.fromarray(arr, "RGBA")
        if comp == 1 and w > 0 and h > 0:
            pal = np.frombuffer(raw[156 : 156 + 1024], dtype=np.uint8).reshape(256, 4)
            n_px = w * h
            idx = np.frombuffer(raw[mip_offs[0] : mip_offs[0] + n_px], dtype=np.uint8).reshape(h, w)
            rgba = np.empty((h, w, 4), dtype=np.uint8)
            rgba[:, :, 0] = pal[idx, 2]
            rgba[:, :, 1] = pal[idx, 1]
            rgba[:, :, 2] = pal[idx, 0]
            # Limit alpha to mip 0 so a short plane cannot consume the next mip.
            start = mip_offs[0] + n_px
            end = min(len(raw), mip_offs[0] + mip_lens[0]) if mip_lens[0] else len(raw)
            size = (n_px * _alpha_bits + 7) // 8
            if _alpha_bits in (1, 4, 8) and start + size <= end:
                packed = np.frombuffer(raw, dtype=np.uint8, count=size, offset=start)
                alpha = rgba.reshape(-1, 4)[:, 3]
                if _alpha_bits == 8:
                    alpha[:] = packed
                elif _alpha_bits == 4:
                    alpha[::2] = (packed & 0x0F) * 17
                    alpha[1::2] = (packed[: n_px // 2] >> 4) * 17
                else:
                    alpha[:] = np.unpackbits(packed, bitorder="little", count=n_px) * 255
            else:
                rgba[:, :, 3] = 255
            return Image.fromarray(rgba, "RGBA")
    except Exception:
        return None
    return None


def encode_blp1(img: Image.Image) -> bytes:
    """将 PIL Image 编码为魔兽3 原生兼容的 BLP1（256 色调色板 + 8 位独立 Alpha + 完整 Mipmap 链）。"""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    # 生成完整 mipmap 链（直到 1x1），魔兽3 远近视角都需要完整 mipmap 避免发黑/闪烁
    mips: List[Image.Image] = [rgba]
    cw, ch = w, h
    while cw > 1 or ch > 1:
        cw = max(1, cw // 2)
        ch = max(1, ch // 2)
        mips.append(rgba.resize((cw, ch), Image.Resampling.LANCZOS))
        if len(mips) >= 16:
            break

    # 使用 mip0 生成 256 色 RGB 调色板（BLP1 调色板按 B,G,R,0 存储）
    pal_img = rgba.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    raw_pal = pal_img.getpalette() or ([0] * 768)
    if len(raw_pal) < 768:
        raw_pal = raw_pal + [0] * (768 - len(raw_pal))
    pal_bytes = bytearray(1024)
    for i in range(256):
        pal_bytes[i * 4 + 0] = raw_pal[i * 3 + 2]  # B
        pal_bytes[i * 4 + 1] = raw_pal[i * 3 + 1]  # G
        pal_bytes[i * 4 + 2] = raw_pal[i * 3 + 0]  # R
        pal_bytes[i * 4 + 3] = 0

    mip_blobs: List[bytes] = []
    for mi, m_im in enumerate(mips):
        q_im = pal_img if mi == 0 else m_im.convert("RGB").quantize(palette=pal_img, dither=Image.Dither.NONE)
        idx_bytes = q_im.tobytes()
        alpha_bytes = m_im.getchannel("A").tobytes()
        mip_blobs.append(idx_bytes + alpha_bytes)

    header_size = 156
    data_off = header_size + 1024
    mip_offs = [0] * 16
    mip_lens = [0] * 16
    cur = data_off
    for i, blob in enumerate(mip_blobs):
        mip_offs[i] = cur
        mip_lens[i] = len(blob)
        cur += len(blob)

    hdr = struct.pack(
        "<4sIIIIII16I16I",
        b"BLP1",
        1,       # compression = 1 (Paletted / Uncompressed)
        8,       # alpha_bits = 8
        w,
        h,
        5,       # picture_type = 5 (Paletted with alpha)
        1,       # picture_sub_type = 1 (has mipmaps)
        *mip_offs,
        *mip_lens,
    )
    return hdr + bytes(pal_bytes) + b"".join(mip_blobs)


