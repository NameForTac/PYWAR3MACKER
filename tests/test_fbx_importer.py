"""Wave 3B: Comprehensive tests for pure-Python MIT FBX (Binary v7400/v7500 + ASCII) -> glTF 2.0 (.glb) importer.

Covers:
  - Binary FBX v7400 (32-bit headers) & v7500 (64-bit headers) with zlib-compressed arrays, quad triangulation,
    2-bone skinning + TransformLink IBM + Top-4 weight normalization, PreRotation, multi-frame TRS animation,
    multi-material primitive splitting, Z-up + cm->m coordinate normalization, and embedded PNG textures.
  - ASCII FBX fallback parsing & glTF 2.0 export.
  - Bidirectional validation: Studio `gltf_importer.inspect_glb_bytes()` AND real 32-bit `mmr_engine.dll`
    (`mmr_mdx_parse_memory`, `mmr_mdx_get_mesh_geometry`, `mmr_mdx_eval_pose_blend`, `mmr_engine_bake_glb_vat_archetype`).
  - Security/Fuzz gates: zlib bomb, out-of-bounds end_offset, OOB polygon index, NaN vertices, path traversal,
    UNC paths, Windows reserved device names, and NTFS junctions.
  - Studio CLI (`import-fbx` & `import-gltf`) and Qt UI (`War3PyMainWindow` / `QtWorkbenchPage`) integration.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zlib

STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

from war3py_studio.core import fbx_importer, gltf_importer  # noqa: E402
from war3py_studio.core.fbx_importer import FBX_BINARY_MAGIC, FBX_TICK_PER_SEC  # noqa: E402


# ---------------------------------------------------------------------------
# Programmatic Kaydara FBX Binary Encoder (v7400 32-bit & v7500 64-bit)
# ---------------------------------------------------------------------------

def _enc_prop(kind: str, val, *, compress: bool = False) -> bytes:
    k = kind.encode("ascii")
    if kind == "I":
        return k + struct.pack("<i", int(val))
    if kind == "L":
        return k + struct.pack("<q", int(val))
    if kind == "F":
        return k + struct.pack("<f", float(val))
    if kind == "D":
        return k + struct.pack("<d", float(val))
    if kind == "S":
        b = val.encode("utf-8") if isinstance(val, str) else bytes(val)
        return k + struct.pack("<I", len(b)) + b
    if kind == "R":
        b = bytes(val)
        return k + struct.pack("<I", len(b)) + b
    if kind in ("d", "f", "i", "l"):
        fmt_map = {"d": "d", "f": "f", "i": "i", "l": "q"}
        raw = struct.pack(f"<{len(val)}{fmt_map[kind]}", *val)
        if compress:
            payload = zlib.compress(raw)
            return k + struct.pack("<III", len(val), 1, len(payload)) + payload
        return k + struct.pack("<III", len(val), 0, len(raw)) + raw
    raise ValueError(f"unsupported prop kind {kind}")


def _enc_node(name: str, props=(), children=(), *, version: int = 7400, start_offset: int = 0) -> bytes:
    is_64 = version >= 7500
    hdr_size = 25 if is_64 else 13
    name_b = name.encode("utf-8")
    prop_b = b"".join(props)
    child_pos = start_offset + hdr_size + len(name_b) + len(prop_b)
    child_chunks = []
    if children:
        cur = child_pos
        for ch_name, ch_props, ch_children in children:
            encoded = _enc_node(ch_name, ch_props, ch_children, version=version, start_offset=cur)
            child_chunks.append(encoded)
            cur += len(encoded)
        sentinel = b"\x00" * hdr_size
        child_chunks.append(sentinel)
        cur += len(sentinel)
        end_offset = cur
    else:
        end_offset = child_pos
    if is_64:
        hdr = struct.pack("<QQQB", end_offset, len(props), len(prop_b), len(name_b))
    else:
        hdr = struct.pack("<IIIB", end_offset, len(props), len(prop_b), len(name_b))
    return hdr + name_b + prop_b + b"".join(child_chunks)


def _build_fbx_binary(nodes, *, version: int = 7400) -> bytes:
    is_64 = version >= 7500
    hdr_size = 25 if is_64 else 13
    out = bytearray(FBX_BINARY_MAGIC)
    out.extend(struct.pack("<I", version))
    for nm, pr, ch in nodes:
        out.extend(_enc_node(nm, pr, ch, version=version, start_offset=len(out)))
    out.extend(b"\x00" * hdr_size)
    return bytes(out)


def _make_1x1_png() -> bytes:
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x80\x20\xff")
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _build_rigged_sample_fbx(*, version: int = 7400, compress: bool = True, up_axis: int = 2, all_pbr_channels: bool = False) -> bytes:
    """Build a complete rigged + animated + textured + multi-material quad/tri Binary FBX sample."""
    # 6 vertices forming 1 quad (2 tris, mat 0) + 1 tri (mat 1) = 3 triangles total
    verts = [
        -50.0, 0.0, 0.0,    # 0
        50.0, 0.0, 0.0,     # 1
        50.0, 100.0, 0.0,   # 2
        -50.0, 100.0, 0.0,  # 3
        0.0, 160.0, 20.0,   # 4
        -50.0, 160.0, 0.0,  # 5
    ]
    # Quad (0, 1, 2, ~3) + Tri (3, 2, ~4) -> fan triangulates to 3 triangles
    pvi = [0, 1, 2, ~3, 3, 2, ~4]
    normals = [0.0, 0.0, 1.0] * 7
    uvs = [0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.5, 1.0]
    uv_idx = [0, 1, 2, 3, 3, 2, 4]
    mat_idx = [0, 1]

    # Identity & BoneTip bind matrices (flat 16 floats)
    mat_id = [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]
    mat_bone2 = [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 100.0, 0.0, 1.0,
    ]

    t0 = 0
    t1 = int(0.5 * FBX_TICK_PER_SEC)
    t2 = int(1.0 * FBX_TICK_PER_SEC)

    png_bytes = _make_1x1_png()

    nodes = [
        ("FBXHeaderExtension", [], [
            ("FBXVersion", [_enc_prop("I", version)], []),
        ]),
        ("GlobalSettings", [], [
            ("Properties70", [], [
                ("P", [_enc_prop("S", "UpAxis"), _enc_prop("S", "int"), _enc_prop("S", "Integer"), _enc_prop("S", ""), _enc_prop("I", up_axis)], []),
                ("P", [_enc_prop("S", "UpAxisSign"), _enc_prop("S", "int"), _enc_prop("S", "Integer"), _enc_prop("S", ""), _enc_prop("I", 1)], []),
                ("P", [_enc_prop("S", "UnitScaleFactor"), _enc_prop("S", "double"), _enc_prop("S", "Number"), _enc_prop("S", ""), _enc_prop("D", 1.0)], []),
            ]),
        ]),
        ("Objects", [], [
            # Geometry ID=100
            ("Geometry", [_enc_prop("L", 100), _enc_prop("S", "HeroMesh\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                ("Vertices", [_enc_prop("d", verts, compress=compress)], []),
                ("PolygonVertexIndex", [_enc_prop("i", pvi, compress=compress)], []),
                ("LayerElementNormal", [_enc_prop("I", 0)], [
                    ("MappingInformationType", [_enc_prop("S", "ByPolygonVertex")], []),
                    ("ReferenceInformationType", [_enc_prop("S", "Direct")], []),
                    ("Normals", [_enc_prop("d", normals, compress=compress)], []),
                ]),
                ("LayerElementUV", [_enc_prop("I", 0)], [
                    ("MappingInformationType", [_enc_prop("S", "ByPolygonVertex")], []),
                    ("ReferenceInformationType", [_enc_prop("S", "IndexToDirect")], []),
                    ("UV", [_enc_prop("d", uvs, compress=compress)], []),
                    ("UVIndex", [_enc_prop("i", uv_idx, compress=compress)], []),
                ]),
                ("LayerElementMaterial", [_enc_prop("I", 0)], [
                    ("MappingInformationType", [_enc_prop("S", "ByPolygon")], []),
                    ("ReferenceInformationType", [_enc_prop("S", "IndexToDirect")], []),
                    ("Materials", [_enc_prop("i", mat_idx, compress=compress)], []),
                ]),
            ]),
            # Mesh Model ID=200
            ("Model", [_enc_prop("L", 200), _enc_prop("S", "HeroModel\x00\x01Model"), _enc_prop("S", "Mesh")], [
                ("Properties70", [], [
                    ("P", [_enc_prop("S", "Lcl Translation"), _enc_prop("S", "Lcl Translation"), _enc_prop("S", ""), _enc_prop("S", "A"), _enc_prop("D", 0.0), _enc_prop("D", 0.0), _enc_prop("D", 0.0)], []),
                ]),
            ]),
            # Bone 0 (Root) ID=201
            ("Model", [_enc_prop("L", 201), _enc_prop("S", "BoneRoot\x00\x01Model"), _enc_prop("S", "LimbNode")], [
                ("Properties70", [], [
                    ("P", [_enc_prop("S", "Lcl Translation"), _enc_prop("S", "Lcl Translation"), _enc_prop("S", ""), _enc_prop("S", "A"), _enc_prop("D", 0.0), _enc_prop("D", 0.0), _enc_prop("D", 0.0)], []),
                    ("P", [_enc_prop("S", "PreRotation"), _enc_prop("S", "Vector3D"), _enc_prop("S", "Vector"), _enc_prop("S", ""), _enc_prop("D", 0.0), _enc_prop("D", 0.0), _enc_prop("D", 0.0)], []),
                ]),
            ]),
            # Bone 1 (Tip) ID=202
            ("Model", [_enc_prop("L", 202), _enc_prop("S", "BoneTip\x00\x01Model"), _enc_prop("S", "LimbNode")], [
                ("Properties70", [], [
                    ("P", [_enc_prop("S", "Lcl Translation"), _enc_prop("S", "Lcl Translation"), _enc_prop("S", ""), _enc_prop("S", "A"), _enc_prop("D", 0.0), _enc_prop("D", 100.0), _enc_prop("D", 0.0)], []),
                    ("P", [_enc_prop("S", "PreRotation"), _enc_prop("S", "Vector3D"), _enc_prop("S", "Vector"), _enc_prop("S", ""), _enc_prop("D", 0.0), _enc_prop("D", 15.0), _enc_prop("D", 0.0)], []),
                ]),
            ]),
            # Skin ID=300 + Clusters 301 & 302
            ("Deformer", [_enc_prop("L", 300), _enc_prop("S", "Skin\x00\x01Deformer"), _enc_prop("S", "Skin")], []),
            ("Deformer", [_enc_prop("L", 301), _enc_prop("S", "ClusterRoot\x00\x01Deformer"), _enc_prop("S", "Cluster")], [
                ("Indexes", [_enc_prop("i", [0, 1, 2, 3], compress=compress)], []),
                ("Weights", [_enc_prop("d", [1.0, 1.0, 0.4, 0.4], compress=compress)], []),
                ("Transform", [_enc_prop("d", mat_id, compress=compress)], []),
                ("TransformLink", [_enc_prop("d", mat_id, compress=compress)], []),
            ]),
            ("Deformer", [_enc_prop("L", 302), _enc_prop("S", "ClusterTip\x00\x01Deformer"), _enc_prop("S", "Cluster")], [
                ("Indexes", [_enc_prop("i", [2, 3, 4], compress=compress)], []),
                ("Weights", [_enc_prop("d", [0.6, 0.6, 1.0], compress=compress)], []),
                ("Transform", [_enc_prop("d", mat_id, compress=compress)], []),
                ("TransformLink", [_enc_prop("d", mat_bone2, compress=compress)], []),
            ]),
            # Materials 400 & 401 + Texture 410 + Embedded PNG Video 420
            ("Material", [_enc_prop("L", 400), _enc_prop("S", "ArmorMat\x00\x01Material"), _enc_prop("S", "")], [
                ("Properties70", [], [
                    ("P", [_enc_prop("S", "DiffuseColor"), _enc_prop("S", "Color"), _enc_prop("S", ""), _enc_prop("S", "A"), _enc_prop("D", 0.9), _enc_prop("D", 0.7), _enc_prop("D", 0.2)], []),
                    *([("P", [_enc_prop("S", "Metallic"), _enc_prop("S", "Number"), _enc_prop("S", ""), _enc_prop("S", "A"), _enc_prop("D", 0.6)], []),
                       ("P", [_enc_prop("S", "Roughness"), _enc_prop("S", "Number"), _enc_prop("S", ""), _enc_prop("S", "A"), _enc_prop("D", 0.35)], []),
                       ("P", [_enc_prop("S", "EmissiveColor"), _enc_prop("S", "Color"), _enc_prop("S", ""), _enc_prop("S", "A"), _enc_prop("D", 0.1), _enc_prop("D", 0.2), _enc_prop("D", 0.3)], [])] if all_pbr_channels else []),
                ]),
            ]),
            ("Material", [_enc_prop("L", 401), _enc_prop("S", "CapeMat\x00\x01Material"), _enc_prop("S", "")], [
                ("Properties70", [], [
                    ("P", [_enc_prop("S", "DiffuseColor"), _enc_prop("S", "Color"), _enc_prop("S", ""), _enc_prop("S", "A"), _enc_prop("D", 0.8), _enc_prop("D", 0.1), _enc_prop("D", 0.1)], []),
                ]),
            ]),
            ("Texture", [_enc_prop("L", 410), _enc_prop("S", "DiffuseTex\x00\x01Texture"), _enc_prop("S", "")], []),
            ("Video", [_enc_prop("L", 420), _enc_prop("S", "DiffusePng\x00\x01Video"), _enc_prop("S", "Clip")], [
                ("Content", [_enc_prop("R", png_bytes)], []),
            ]),
            *([("Texture", [_enc_prop("L", tid), _enc_prop("S", name + "\x00\x01Texture"), _enc_prop("S", "")], []) for tid, name in ((411, "NormalTex"), (412, "MetallicRoughnessTex"), (413, "EmissiveTex"))] if all_pbr_channels else []),
            *([("Video", [_enc_prop("L", vid), _enc_prop("S", name + "\x00\x01Video"), _enc_prop("S", "Clip")], [("Content", [_enc_prop("R", png_bytes)], [])]) for vid, name in ((421, "NormalPng"), (422, "MetallicRoughnessPng"), (423, "EmissivePng"))] if all_pbr_channels else []),
            # AnimationStack 500 -> Layer 501 -> CurveNodes 502(R) & 503(T) -> Curves 510..512
            ("AnimationStack", [_enc_prop("L", 500), _enc_prop("S", "Attack_Slash\x00\x01AnimStack"), _enc_prop("S", "")], []),
            ("AnimationLayer", [_enc_prop("L", 501), _enc_prop("S", "BaseLayer\x00\x01AnimLayer"), _enc_prop("S", "")], []),
            ("AnimationCurveNode", [_enc_prop("L", 502), _enc_prop("S", "R\x00\x01AnimCurveNode"), _enc_prop("S", "")], []),
            ("AnimationCurveNode", [_enc_prop("L", 503), _enc_prop("S", "T\x00\x01AnimCurveNode"), _enc_prop("S", "")], []),
            ("AnimationCurve", [_enc_prop("L", 510), _enc_prop("S", "\x00\x01AnimCurve"), _enc_prop("S", "")], [
                ("KeyTime", [_enc_prop("l", [t0, t1, t2], compress=compress)], []),
                ("KeyValueFloat", [_enc_prop("f", [0.0, 45.0, 0.0], compress=compress)], []),
            ]),
            ("AnimationCurve", [_enc_prop("L", 511), _enc_prop("S", "\x00\x01AnimCurve"), _enc_prop("S", "")], [
                ("KeyTime", [_enc_prop("l", [t0, t1, t2], compress=compress)], []),
                ("KeyValueFloat", [_enc_prop("f", [0.0, 20.0, 0.0], compress=compress)], []),
            ]),
        ]),
        ("Connections", [], [
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 200), _enc_prop("L", 0)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 201), _enc_prop("L", 0)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 202), _enc_prop("L", 201)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 100), _enc_prop("L", 200)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 300), _enc_prop("L", 100)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 301), _enc_prop("L", 300)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 302), _enc_prop("L", 300)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 201), _enc_prop("L", 301)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 202), _enc_prop("L", 302)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 400), _enc_prop("L", 200)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 401), _enc_prop("L", 200)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 420), _enc_prop("L", 410)], []),
            ("C", [_enc_prop("S", "OP"), _enc_prop("L", 410), _enc_prop("L", 400), _enc_prop("S", "DiffuseColor")], []),
            *([("C", [_enc_prop("S", "OO"), _enc_prop("L", vid), _enc_prop("L", tid)], []) for tid, vid in ((411, 421), (412, 422), (413, 423))] if all_pbr_channels else []),
            *([("C", [_enc_prop("S", "OP"), _enc_prop("L", tid), _enc_prop("L", 400), _enc_prop("S", prop)], []) for tid, prop in ((411, "NormalMap"), (412, "MetallicRoughness"), (413, "EmissiveColor"))] if all_pbr_channels else []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 501), _enc_prop("L", 500)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 502), _enc_prop("L", 501)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 503), _enc_prop("L", 501)], []),
            ("C", [_enc_prop("S", "OP"), _enc_prop("L", 502), _enc_prop("L", 202), _enc_prop("S", "Lcl Rotation")], []),
            ("C", [_enc_prop("S", "OP"), _enc_prop("L", 503), _enc_prop("L", 201), _enc_prop("S", "Lcl Translation")], []),
            ("C", [_enc_prop("S", "OP"), _enc_prop("L", 510), _enc_prop("L", 502), _enc_prop("S", "d|Z")], []),
            ("C", [_enc_prop("S", "OP"), _enc_prop("L", 511), _enc_prop("L", 503), _enc_prop("S", "d|Y")], []),
        ]),
    ]
    return _build_fbx_binary(nodes, version=version)


def _build_ascii_sample_fbx() -> bytes:
    return (
        "; FBX 7.4.0 project file\n"
        "FBXHeaderExtension:  {\n"
        "    FBXVersion: 7400\n"
        "}\n"
        "GlobalSettings:  {\n"
        "    Properties70:  {\n"
        '        P: "UpAxis", "int", "Integer", "", 1\n'
        '        P: "UnitScaleFactor", "double", "Number", "", 100.0\n'
        "    }\n"
        "}\n"
        "Objects:  {\n"
        '    Geometry: 10, "Geometry::QuadMesh", "Mesh" {\n'
        "        Vertices: *12 {\n"
        "            a: -1.0, 0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 2.0, 0.0, -1.0, 2.0, 0.0\n"
        "        }\n"
        "        PolygonVertexIndex: *4 {\n"
        "            a: 0, 1, 2, -4\n"
        "        }\n"
        "        LayerElementUV: 0 {\n"
        '            MappingInformationType: "ByPolygonVertex"\n'
        '            ReferenceInformationType: "Direct"\n'
        "            UV: *8 {\n"
        "                a: 0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0\n"
        "            }\n"
        "        }\n"
        "    }\n"
        '    Model: 20, "Model::QuadNode", "Mesh" {\n'
        "        Properties70:  {\n"
        '            P: "Lcl Translation", "Lcl Translation", "", "A", 0.0, 0.0, 0.0\n'
        "        }\n"
        "    }\n"
        '    Material: 30, "Material::GoldMat", "" {\n'
        "        Properties70:  {\n"
        '            P: "DiffuseColor", "Color", "", "A", 1.0, 0.85, 0.2\n'
        "        }\n"
        "    }\n"
        "}\n"
        "Connections:  {\n"
        '    C: "OO", 20, 0\n'
        '    C: "OO", 10, 20\n'
        '    C: "OO", 30, 20\n'
        "}\n"
    ).encode("utf-8")


# ---------------------------------------------------------------------------
# Unit & Integration Tests
# ---------------------------------------------------------------------------

class TestFbxBinaryAndAsciiConversion(unittest.TestCase):
    def test_fbx_material_op_links_extract_all_pbr_texture_channels(self):
        glb, _report = fbx_importer.convert_fbx_bytes_to_glb(
            _build_rigged_sample_fbx(all_pbr_channels=True), scale="1.0"
        )
        descriptors = gltf_importer.extract_pbr_material_descriptors(glb)
        armor = next(item for item in descriptors if item["name"] == "ArmorMat")
        self.assertIsNotNone(armor["albedo"]["texture_index"])
        self.assertIsNotNone(armor["normal"]["texture_index"])
        self.assertIsNotNone(armor["metallic_roughness"]["texture_index"])
        self.assertIsNotNone(armor["emissive"]["texture_index"])
        self.assertEqual(armor["emissive"]["factor"], [0.1, 0.2, 0.3])

    def test_binary_v7400_and_v7500_rigged_animated_textured_and_real_dll_vat(self) -> None:
        for ver in (7400, 7500):
            with self.subTest(fbx_version=ver):
                raw_fbx = _build_rigged_sample_fbx(version=ver, compress=True, up_axis=2)
                glb_bytes, report = fbx_importer.convert_fbx_bytes_to_glb(raw_fbx, scale="auto", source_name=f"hero_{ver}")

                self.assertEqual(report.fbx_format, "binary")
                self.assertEqual(report.fbx_version, ver)
                self.assertEqual(report.meshes, 1)
                self.assertEqual(report.primitives, 2)  # 2 materials -> 2 glTF primitives
                self.assertEqual(report.triangles, 3)   # 1 quad (2 tris) + 1 tri
                self.assertEqual(report.bones, 2)
                self.assertEqual(report.skins, 1)
                self.assertEqual(report.materials, 2)
                self.assertEqual(report.embedded_textures, 1)
                self.assertEqual(len(report.animations), 1)
                self.assertEqual(report.animations[0]["name"], "Attack_Slash")
                self.assertEqual(report.animations[0]["duration_ms"], 1000)
                self.assertTrue(report.coord_normalization["axis_converted_to_yup"])
                self.assertAlmostEqual(report.coord_normalization["applied_scale"], 0.01, places=6)

                # Studio gltf_importer strict inspection passes
                summary = gltf_importer.inspect_glb_bytes(glb_bytes)
                self.assertEqual(summary.triangles, 3)
                self.assertEqual(summary.bones, 2)
                self.assertEqual(summary.embedded_textures, 1)
                self.assertEqual(summary.texture_mime_types, ["image/png"])
                self.assertAlmostEqual(summary.bounds_min[0], -0.5, places=4)
                self.assertAlmostEqual(summary.bounds_max[1], 1.6, places=4)

                # Live 32-bit mmr_engine.dll bidirectional validation (parse + geometry + pose blend + VAT bake)
                vat = fbx_importer.run_vat_bake_preflight(glb_bytes, tools_dir=STUDIO_ROOT / "tools")
                self.assertTrue(vat["available"], f"32-bit runtime unavailable: {vat}")
                self.assertTrue(vat["parsed"], f"mmr_mdx_parse_memory failed: {vat}")
                self.assertGreaterEqual(vat["vert_count"], 5)
                self.assertEqual(vat["index_count"], 9)  # 3 triangles * 3 indices
                self.assertGreaterEqual(vat["pose_bones"], 2)
                self.assertTrue(vat["vat_bake_ok"], f"mmr_engine_bake_glb_vat_archetype failed: {vat}")

    def test_ascii_fbx_fallback_conversion_and_real_dll_parse(self) -> None:
        raw_ascii = _build_ascii_sample_fbx()
        glb_bytes, report = fbx_importer.convert_fbx_bytes_to_glb(raw_ascii, scale="auto", source_name="ascii_quad")
        self.assertEqual(report.fbx_format, "ascii")
        self.assertEqual(report.fbx_version, 7400)
        self.assertEqual(report.meshes, 1)
        self.assertEqual(report.triangles, 2)
        self.assertEqual(report.materials, 1)
        self.assertAlmostEqual(report.coord_normalization["applied_scale"], 1.0, places=6)

        summary = gltf_importer.inspect_glb_bytes(glb_bytes)
        self.assertEqual(summary.triangles, 2)
        self.assertAlmostEqual(summary.bounds_max[1], 2.0, places=4)

        vat = fbx_importer.run_vat_bake_preflight(glb_bytes, tools_dir=STUDIO_ROOT / "tools")
        self.assertTrue(vat["available"])
        self.assertTrue(vat["parsed"], f"ASCII FBX->GLB parse failed in 32-bit DLL: {vat}")
        self.assertEqual(vat["index_count"], 6)
        self.assertTrue(vat["vat_bake_ok"], f"ASCII FBX->GLB VAT bake failed: {vat}")

    def test_explicit_scale_and_wc3_scale_modes(self) -> None:
        raw_fbx = _build_rigged_sample_fbx(version=7400, compress=False, up_axis=1)
        glb_1, rep_1 = fbx_importer.convert_fbx_bytes_to_glb(raw_fbx, scale="1.0")
        self.assertAlmostEqual(rep_1.coord_normalization["applied_scale"], 1.0, places=6)
        self.assertFalse(rep_1.coord_normalization["axis_converted_to_yup"])
        s1 = gltf_importer.inspect_glb_bytes(glb_1)
        self.assertAlmostEqual(s1.bounds_max[0], 50.0, places=3)

        _, rep_wc3 = fbx_importer.convert_fbx_bytes_to_glb(raw_fbx, scale="wc3")
        self.assertAlmostEqual(rep_wc3.coord_normalization["applied_scale"], 1.0, places=6)

        with self.assertRaises(ValueError):
            fbx_importer.convert_fbx_bytes_to_glb(raw_fbx, scale="-2.0")

    def test_top4_skin_weight_normalization_and_unweighted_vertex_fallback(self) -> None:
        # 1 triangle: cp 0 influenced by 6 bones, cp 1 unweighted, cp 2 influenced by 1 bone
        bone_nodes = []
        cluster_nodes = []
        conns = [
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 200), _enc_prop("L", 0)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 100), _enc_prop("L", 200)], []),
            ("C", [_enc_prop("S", "OO"), _enc_prop("L", 300), _enc_prop("L", 100)], []),
        ]
        weights_for_cp0 = [0.5, 0.4, 0.3, 0.2, 0.05, 0.01]
        for idx, w in enumerate(weights_for_cp0):
            bid = 210 + idx
            cid = 310 + idx
            bone_nodes.append(("Model", [_enc_prop("L", bid), _enc_prop("S", f"B{idx}\x00\x01Model"), _enc_prop("S", "LimbNode")], []))
            idxs = [0, 2] if idx == 0 else [0]
            wgts = [w, 0.7] if idx == 0 else [w]
            cluster_nodes.append(("Deformer", [_enc_prop("L", cid), _enc_prop("S", f"C{idx}\x00\x01Deformer"), _enc_prop("S", "Cluster")], [
                ("Indexes", [_enc_prop("i", idxs)], []),
                ("Weights", [_enc_prop("d", wgts)], []),
            ]))
            conns.append(("C", [_enc_prop("S", "OO"), _enc_prop("L", bid), _enc_prop("L", 0)], []))
            conns.append(("C", [_enc_prop("S", "OO"), _enc_prop("L", cid), _enc_prop("L", 300)], []))
            conns.append(("C", [_enc_prop("S", "OO"), _enc_prop("L", bid), _enc_prop("L", cid)], []))

        fbx = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 100), _enc_prop("S", "M\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [0.0, 0.0, 0.0, 10.0, 0.0, 0.0, 0.0, 10.0, 0.0])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, ~2])], []),
                ]),
                ("Model", [_enc_prop("L", 200), _enc_prop("S", "Mesh\x00\x01Model"), _enc_prop("S", "Mesh")], []),
                ("Deformer", [_enc_prop("L", 300), _enc_prop("S", "Skin\x00\x01Deformer"), _enc_prop("S", "Skin")], []),
                *bone_nodes,
                *cluster_nodes,
            ]),
            ("Connections", [], conns),
        ], version=7400)
        glb, rep = fbx_importer.convert_fbx_bytes_to_glb(fbx, scale="1.0")
        self.assertEqual(rep.bones, 6)
        doc, blob = gltf_importer._chunks(glb)
        w_acc = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["WEIGHTS_0"]]
        w_bv = doc["bufferViews"][w_acc["bufferView"]]
        for vi in range(3):
            w4 = struct.unpack_from("<4f", blob, w_bv["byteOffset"] + vi * 16)
            self.assertAlmostEqual(sum(w4), 1.0, places=5)
            self.assertTrue(all(x >= 0.0 for x in w4))

    def test_prerotation_euler_orders_and_shortest_arc_quaternions(self) -> None:
        # Verify all 6 FBX rotation orders produce unit quaternions & shortest-arc animation continuity across 180 deg
        for order in range(6):
            q = fbx_importer._euler_deg_to_quat(35.0, -70.0, 125.0, order)
            norm = sum(c * c for c in q) ** 0.5
            self.assertAlmostEqual(norm, 1.0, places=6)

        t0, t1, t2 = 0, int(0.5 * FBX_TICK_PER_SEC), int(1.0 * FBX_TICK_PER_SEC)
        fbx = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 10), _enc_prop("S", "G\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, ~2])], []),
                ]),
                ("Model", [_enc_prop("L", 20), _enc_prop("S", "Spinner\x00\x01Model"), _enc_prop("S", "Mesh")], [
                    ("Properties70", [], [
                        ("P", [_enc_prop("S", "PreRotation"), _enc_prop("S", "Vector3D"), _enc_prop("S", ""), _enc_prop("S", ""), _enc_prop("D", 10.0), _enc_prop("D", 0.0), _enc_prop("D", 0.0)], []),
                    ]),
                ]),
                ("AnimationStack", [_enc_prop("L", 30), _enc_prop("S", "Spin360\x00\x01AnimStack"), _enc_prop("S", "")], []),
                ("AnimationLayer", [_enc_prop("L", 31), _enc_prop("S", "L0\x00\x01AnimLayer"), _enc_prop("S", "")], []),
                ("AnimationCurveNode", [_enc_prop("L", 32), _enc_prop("S", "R\x00\x01AnimCurveNode"), _enc_prop("S", "")], []),
                ("AnimationCurve", [_enc_prop("L", 33), _enc_prop("S", "\x00\x01AnimCurve"), _enc_prop("S", "")], [
                    ("KeyTime", [_enc_prop("l", [t0, t1, t2])], []),
                    ("KeyValueFloat", [_enc_prop("f", [170.0, 195.0, 220.0])], []),
                ]),
            ]),
            ("Connections", [], [
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 20), _enc_prop("L", 0)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 10), _enc_prop("L", 20)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 31), _enc_prop("L", 30)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 32), _enc_prop("L", 31)], []),
                ("C", [_enc_prop("S", "OP"), _enc_prop("L", 32), _enc_prop("L", 20), _enc_prop("S", "Lcl Rotation")], []),
                ("C", [_enc_prop("S", "OP"), _enc_prop("L", 33), _enc_prop("L", 32), _enc_prop("S", "d|Y")], []),
            ]),
        ], version=7400)
        glb, _ = fbx_importer.convert_fbx_bytes_to_glb(fbx, scale="1.0")
        doc, blob = gltf_importer._chunks(glb)
        out_acc = doc["accessors"][doc["animations"][0]["samplers"][0]["output"]]
        bv = doc["bufferViews"][out_acc["bufferView"]]
        qs = [struct.unpack_from("<4f", blob, bv["byteOffset"] + i * 16) for i in range(out_acc["count"])]
        for i in range(len(qs) - 1):
            dot = sum(qs[i][k] * qs[i + 1][k] for k in range(4))
            self.assertGreaterEqual(dot, 0.0, "adjacent animation quaternions must maintain shortest-arc continuity")

    def test_embedded_jpeg_webp_tga_mime_and_ngon_cyclic_parent_recovery(self) -> None:
        jpeg_sig = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01"
        webp_sig = b"RIFF\x10\x00\x00\x00WEBPVP8 \x00\x00\x00\x00"
        tga_sig = bytes([0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 32, 0, 255, 0, 0, 255])
        # Pentagon (5 verts -> 3 fan triangles) + cyclic parent (20 <-> 21) recovered safely
        fbx = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 10), _enc_prop("S", "Pent\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [
                        0.0, 0.0, 0.0,  2.0, 0.0, 0.0,  3.0, 2.0, 0.0,  1.0, 3.0, 0.0,  -1.0, 2.0, 0.0,
                    ])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, 2, 3, ~4])], []),
                ]),
                ("Model", [_enc_prop("L", 20), _enc_prop("S", "A\x00\x01Model"), _enc_prop("S", "Mesh")], []),
                ("Model", [_enc_prop("L", 21), _enc_prop("S", "B\x00\x01Model"), _enc_prop("S", "Null")], []),
                ("Video", [_enc_prop("L", 40), _enc_prop("S", "J\x00\x01Video"), _enc_prop("S", "Clip")], [("Content", [_enc_prop("R", jpeg_sig)], [])]),
                ("Video", [_enc_prop("L", 41), _enc_prop("S", "W\x00\x01Video"), _enc_prop("S", "Clip")], [("Content", [_enc_prop("R", webp_sig)], [])]),
                ("Video", [_enc_prop("L", 42), _enc_prop("S", "T\x00\x01Video"), _enc_prop("S", "Clip")], [("Content", [_enc_prop("R", tga_sig)], [])]),
            ]),
            ("Connections", [], [
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 20), _enc_prop("L", 21)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 21), _enc_prop("L", 20)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 10), _enc_prop("L", 20)], []),
            ]),
        ], version=7400)
        glb, rep = fbx_importer.convert_fbx_bytes_to_glb(fbx, scale="1.0")
        self.assertEqual(rep.triangles, 3)  # pentagon fan -> 3 tris
        self.assertEqual(rep.embedded_textures, 3)
        self.assertTrue(any("cyclic" in w for w in rep.warnings))
        summary = gltf_importer.inspect_glb_bytes(glb)
        self.assertEqual(summary.texture_mime_types, ["image/jpeg", "image/webp", "image/x-tga"])

    def test_binary_fbx_seeded_fuzz_mutations_never_crash_unhandled(self) -> None:
        import random

        base = _build_rigged_sample_fbx(version=7400, compress=True)
        rng = random.Random(20261225)
        for i in range(64):
            mut = bytearray(base)
            mode = i % 4
            if mode == 0:
                cut = rng.randint(1, len(mut) - 1)
                mut = mut[:cut]
            elif mode == 1:
                for _ in range(4):
                    pos = rng.randint(23, len(mut) - 1)
                    mut[pos] ^= rng.randint(1, 255)
            elif mode == 2:
                pos = rng.randint(27, len(mut) - 4)
                struct.pack_into("<I", mut, pos, 0x7FFFFFFF)
            else:
                mut = mut[:27] + bytes(rng.getrandbits(8) for _ in range(48))
            try:
                glb, _ = fbx_importer.convert_fbx_bytes_to_glb(bytes(mut))
                gltf_importer.inspect_glb_bytes(glb)
            except ValueError:
                pass  # Expected clean rejection; any other exception fails the test!


class TestFbxSecurityAndFuzzGates(unittest.TestCase):
    def test_zlib_decompression_bomb_and_corrupt_streams_blocked(self) -> None:
        # 1. Claimed array length > MAX_DECOMPRESSED_BYTES (200M doubles)
        bomb_prop = b"d" + struct.pack("<III", 30_000_000, 1, 2) + b"\x78\x9c"
        hdr = struct.pack("<IIIB", 27 + 13 + 8 + len(bomb_prop), 1, len(bomb_prop), 8)
        bomb_fbx = FBX_BINARY_MAGIC + struct.pack("<I", 7400) + hdr + b"Vertices" + bomb_prop + (b"\x00" * 13)
        with self.assertRaisesRegex(ValueError, "cap|budget|exceeds"):
            fbx_importer.parse_fbx_bytes(bomb_fbx)

        # 2. Stream expands larger than claimed array length (actual decompression bomb)
        huge_zero = zlib.compress(b"\x00" * 100_000)
        mismatch_prop = b"i" + struct.pack("<III", 4, 1, len(huge_zero)) + huge_zero
        hdr2 = struct.pack("<IIIB", 27 + 13 + 8 + len(mismatch_prop), 1, len(mismatch_prop), 8)
        mismatch_fbx = FBX_BINARY_MAGIC + struct.pack("<I", 7400) + hdr2 + b"Vertices" + mismatch_prop + (b"\x00" * 13)
        with self.assertRaisesRegex(ValueError, "bomb|mismatch"):
            fbx_importer.parse_fbx_bytes(mismatch_fbx)

    def test_malformed_bounds_nan_and_oob_indices_rejected(self) -> None:
        # 1. Invalid magic / garbage
        with self.assertRaises(ValueError):
            fbx_importer.convert_fbx_bytes_to_glb(b"NOT_AN_FBX_FILE_0000")

        # 2. Truncated binary header
        with self.assertRaises(ValueError):
            fbx_importer.convert_fbx_bytes_to_glb(FBX_BINARY_MAGIC + struct.pack("<I", 7400) + b"\x01\x02")

        # 3. Out-of-bounds PolygonVertexIndex
        bad_oob = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 1), _enc_prop("S", "Bad\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, ~99])], []),
                ]),
            ]),
        ], version=7400)
        with self.assertRaisesRegex(ValueError, "out of bounds"):
            fbx_importer.convert_fbx_bytes_to_glb(bad_oob)

        # 4. NaN vertex rejected
        bad_nan = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 1), _enc_prop("S", "NaN\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [float("nan"), 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, ~2])], []),
                ]),
            ]),
        ], version=7400)
        with self.assertRaisesRegex(ValueError, "non-finite"):
            fbx_importer.convert_fbx_bytes_to_glb(bad_nan)

    def test_path_hygiene_blocks_traversal_unc_reserved_and_junction(self) -> None:
        for bad in (
            r"..\escape.fbx",
            r"models/../../evil.fbx",
            r"\\attacker\share\evil.fbx",
            "//attacker/share/evil.fbx",
            "CON.fbx",
            "subdir/NUL.fbx",
            "bad\x00name.fbx",
        ):
            with self.assertRaises(ValueError, msg=f"failed to reject unsafe path: {bad!r}"):
                fbx_importer.validate_safe_fs_path(bad)

        # Real Windows NTFS junction check (input junction + proj/assets/models output junction + cli import-gltf)
        if os.name == "nt":
            from war3py_studio.cli import run_cli

            with tempfile.TemporaryDirectory() as td:
                real_dir = Path(td) / "real_dir"
                real_dir.mkdir()
                real_fbx = real_dir / "hero.fbx"
                real_fbx.write_bytes(_build_ascii_sample_fbx())
                junc_dir = Path(td) / "junc_dir"
                rc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(junc_dir), str(real_dir)],
                    capture_output=True,
                    check=False,
                ).returncode
                if rc == 0:
                    try:
                        with self.assertRaisesRegex(ValueError, "junction|symlink"):
                            fbx_importer.validate_safe_fs_path(junc_dir / "hero.fbx", must_exist=True)
                        # PoC #520-1b: cli import-gltf must NOT .resolve() away junction before fbx validation
                        proj_cli = Path(td) / "proj_cli"
                        proj_cli.mkdir()
                        with self.assertRaisesRegex(ValueError, "junction|symlink"):
                            run_cli(["import-gltf", str(junc_dir / "hero.fbx"), "--out", str(proj_cli)])
                        self.assertFalse((proj_cli / "assets" / "models" / "hero.glb").exists())
                    finally:
                        subprocess.run(["cmd", "/c", "rmdir", str(junc_dir)], capture_output=True, check=False)

                # PoC #520-1a: NTFS Junction placed at proj/assets/models must be blocked before writing outside
                outside_dir = Path(td) / "outside_escape"
                outside_dir.mkdir()
                proj_junc = Path(td) / "proj_junc"
                (proj_junc / "assets").mkdir(parents=True)
                models_junc = proj_junc / "assets" / "models"
                rc2 = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(models_junc), str(outside_dir)],
                    capture_output=True,
                    check=False,
                ).returncode
                if rc2 == 0:
                    try:
                        with self.assertRaisesRegex(ValueError, "junction|symlink"):
                            fbx_importer.import_fbx_to_project(real_fbx, proj_junc)
                        self.assertEqual(list(outside_dir.iterdir()), [])
                    finally:
                        subprocess.run(["cmd", "/c", "rmdir", str(models_junc)], capture_output=True, check=False)

    def test_audit_poc_f32_timestamp_collapse_unsorted_and_cluster_nan_and_f64_overflow(self) -> None:
        # PoC #520-2: timestamps at 1000.0s & 1000.00002s (within float32 ULP) + unsorted KeyTime
        t_a = int(1000.0 * FBX_TICK_PER_SEC)
        t_b = int(1000.00002 * FBX_TICK_PER_SEC)
        t_c = int(1001.0 * FBX_TICK_PER_SEC)
        fbx_ts = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 10), _enc_prop("S", "G\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, ~2])], []),
                ]),
                ("Model", [_enc_prop("L", 20), _enc_prop("S", "M\x00\x01Model"), _enc_prop("S", "Mesh")], []),
                ("AnimationStack", [_enc_prop("L", 30), _enc_prop("S", "LongTimeline\x00\x01AnimStack"), _enc_prop("S", "")], []),
                ("AnimationLayer", [_enc_prop("L", 31), _enc_prop("S", "L0\x00\x01AnimLayer"), _enc_prop("S", "")], []),
                ("AnimationCurveNode", [_enc_prop("L", 32), _enc_prop("S", "T\x00\x01AnimCurveNode"), _enc_prop("S", "")], []),
                ("AnimationCurve", [_enc_prop("L", 33), _enc_prop("S", "\x00\x01AnimCurve"), _enc_prop("S", "")], [
                    # Deliberately unsorted + sub-ULP spacing at 1000s
                    ("KeyTime", [_enc_prop("l", [t_c, t_a, t_b])], []),
                    ("KeyValueFloat", [_enc_prop("f", [5.0, 0.0, 1.0])], []),
                ]),
            ]),
            ("Connections", [], [
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 20), _enc_prop("L", 0)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 10), _enc_prop("L", 20)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 31), _enc_prop("L", 30)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 32), _enc_prop("L", 31)], []),
                ("C", [_enc_prop("S", "OP"), _enc_prop("L", 32), _enc_prop("L", 20), _enc_prop("S", "Lcl Translation")], []),
                ("C", [_enc_prop("S", "OP"), _enc_prop("L", 33), _enc_prop("L", 32), _enc_prop("S", "d|X")], []),
            ]),
        ], version=7400)
        glb_ts, _ = fbx_importer.convert_fbx_bytes_to_glb(fbx_ts, scale="1.0")
        gltf_importer.inspect_glb_bytes(glb_ts)
        vat_ts = fbx_importer.run_vat_bake_preflight(glb_ts, tools_dir=STUDIO_ROOT / "tools")
        self.assertTrue(vat_ts["parsed"], f"32-bit DLL rejected high-timestamp GLB: {vat_ts}")

        # Timestamp > 100000.0s rejected cleanly with ValueError
        t_huge = int(200_000.0 * FBX_TICK_PER_SEC)
        fbx_huge_t = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 10), _enc_prop("S", "G\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, ~2])], []),
                ]),
                ("Model", [_enc_prop("L", 20), _enc_prop("S", "M\x00\x01Model"), _enc_prop("S", "Mesh")], []),
                ("AnimationStack", [_enc_prop("L", 30), _enc_prop("S", "TooLong\x00\x01AnimStack"), _enc_prop("S", "")], []),
                ("AnimationLayer", [_enc_prop("L", 31), _enc_prop("S", "L0\x00\x01AnimLayer"), _enc_prop("S", "")], []),
                ("AnimationCurveNode", [_enc_prop("L", 32), _enc_prop("S", "T\x00\x01AnimCurveNode"), _enc_prop("S", "")], []),
                ("AnimationCurve", [_enc_prop("L", 33), _enc_prop("S", "\x00\x01AnimCurve"), _enc_prop("S", "")], [
                    ("KeyTime", [_enc_prop("l", [0, t_huge])], []),
                    ("KeyValueFloat", [_enc_prop("f", [0.0, 1.0])], []),
                ]),
            ]),
            ("Connections", [], [
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 20), _enc_prop("L", 0)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 10), _enc_prop("L", 20)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 31), _enc_prop("L", 30)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 32), _enc_prop("L", 31)], []),
                ("C", [_enc_prop("S", "OP"), _enc_prop("L", 32), _enc_prop("L", 20), _enc_prop("S", "Lcl Translation")], []),
                ("C", [_enc_prop("S", "OP"), _enc_prop("L", 33), _enc_prop("L", 32), _enc_prop("S", "d|X")], []),
            ]),
        ], version=7400)
        with self.assertRaises(ValueError):
            fbx_importer.convert_fbx_bytes_to_glb(fbx_huge_t, scale="1.0")

        # PoC #520-3a: Cluster.Transform containing NaN must NOT poison GLB IBM (32-bit DLL must parse & bake)
        mat_id = [1.0, 0.0, 0.0, 0.0,  0.0, 1.0, 0.0, 0.0,  0.0, 0.0, 1.0, 0.0,  0.0, 0.0, 0.0, 1.0]
        mat_nan = list(mat_id)
        mat_nan[12] = float("nan")
        fbx_nan_tr = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 100), _enc_prop("S", "M\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, ~2])], []),
                ]),
                ("Model", [_enc_prop("L", 200), _enc_prop("S", "Mesh\x00\x01Model"), _enc_prop("S", "Mesh")], []),
                ("Model", [_enc_prop("L", 201), _enc_prop("S", "Bone0\x00\x01Model"), _enc_prop("S", "LimbNode")], []),
                ("Deformer", [_enc_prop("L", 300), _enc_prop("S", "Skin\x00\x01Deformer"), _enc_prop("S", "Skin")], []),
                ("Deformer", [_enc_prop("L", 301), _enc_prop("S", "Cluster0\x00\x01Deformer"), _enc_prop("S", "Cluster")], [
                    ("Indexes", [_enc_prop("i", [0, 1, 2])], []),
                    ("Weights", [_enc_prop("d", [1.0, 1.0, 1.0])], []),
                    ("Transform", [_enc_prop("d", mat_nan)], []),
                    ("TransformLink", [_enc_prop("d", mat_id)], []),
                ]),
            ]),
            ("Connections", [], [
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 200), _enc_prop("L", 0)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 201), _enc_prop("L", 0)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 100), _enc_prop("L", 200)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 300), _enc_prop("L", 100)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 301), _enc_prop("L", 300)], []),
                ("C", [_enc_prop("S", "OO"), _enc_prop("L", 201), _enc_prop("L", 301)], []),
            ]),
        ], version=7400)
        glb_nan, rep_nan = fbx_importer.convert_fbx_bytes_to_glb(fbx_nan_tr, scale="1.0")
        self.assertTrue(any("Cluster.Transform" in w for w in rep_nan.warnings))
        vat_nan = fbx_importer.run_vat_bake_preflight(glb_nan, tools_dir=STUDIO_ROOT / "tools")
        self.assertTrue(vat_nan["parsed"], f"NaN Cluster.Transform poisoned 32-bit DLL parse: {vat_nan}")
        self.assertTrue(vat_nan["vat_bake_ok"], f"NaN Cluster.Transform broke VAT bake: {vat_nan}")

        # PoC #520-3b: Finite float64 > 3.4e38 (1e100) must raise ValueError, NEVER OverflowError
        fbx_f64_ovf = _build_fbx_binary([
            ("Objects", [], [
                ("Geometry", [_enc_prop("L", 1), _enc_prop("S", "Ovf\x00\x01Geometry"), _enc_prop("S", "Mesh")], [
                    ("Vertices", [_enc_prop("d", [1e100, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0])], []),
                    ("PolygonVertexIndex", [_enc_prop("i", [0, 1, ~2])], []),
                ]),
            ]),
        ], version=7400)
        with self.assertRaises(ValueError):
            fbx_importer.convert_fbx_bytes_to_glb(fbx_f64_ovf, scale="1.0")


class TestFbxCliAndQtUiIntegration(unittest.TestCase):
    def test_cli_import_fbx_direct_out_and_project_mode(self) -> None:
        from war3py_studio.cli import build_parser, run_cli

        parser = build_parser()
        ns = parser.parse_args(["import-fbx", "hero.fbx", "--out", "hero.glb", "--scale", "auto", "--bake-vat-check"])
        self.assertEqual(ns.command, "import-fbx")
        self.assertEqual(ns.scale, "auto")
        self.assertTrue(ns.bake_vat_check)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fbx_path = root / "knight.fbx"
            fbx_path.write_bytes(_build_rigged_sample_fbx(version=7500, compress=True))
            out_glb = root / "out" / "knight.glb"

            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = run_cli([
                    "--tools", str(STUDIO_ROOT / "tools"),
                    "import-fbx", str(fbx_path),
                    "--out", str(out_glb),
                    "--scale", "auto",
                    "--bake-vat-check",
                ])
            self.assertEqual(rc, 0, f"CLI import-fbx failed: {buf.getvalue()}")
            self.assertTrue(out_glb.is_file())
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["summary"]["triangles"], 3)
            self.assertEqual(payload["summary"]["bones"], 2)
            self.assertTrue(payload["vat_check"]["parsed"])
            self.assertTrue(payload["vat_check"]["vat_bake_ok"])

            # Project-mode import (no --out) writes assets/models/knight.glb + .meta.json
            proj_dir = root / "demo_proj"
            proj_dir.mkdir()
            buf2 = io.StringIO()
            with mock.patch("sys.stdout", buf2):
                rc2 = run_cli([
                    "--project", str(proj_dir),
                    "--tools", str(STUDIO_ROOT / "tools"),
                    "import-fbx", str(fbx_path),
                ])
            self.assertEqual(rc2, 0)
            self.assertTrue((proj_dir / "assets" / "models" / "knight.glb").is_file())
            self.assertTrue((proj_dir / "assets" / "models" / "knight.glb.meta.json").is_file())

    def test_qt_main_window_and_workbench_accept_fbx_import(self) -> None:
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui.main_window import War3PyMainWindow
        from war3py_studio.qt_ui.workbench_page import QtWorkbenchPage

        _app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fbx_path = root / "paladin.fbx"
            fbx_path.write_bytes(_build_rigged_sample_fbx(version=7400, compress=True))
            proj_dir = root / "proj"
            proj_dir.mkdir()

            cfg = StudioConfig(project_dir=str(proj_dir), tools_dir=str(STUDIO_ROOT / "tools"))
            wb = QtWorkbenchPage(lambda: cfg, lambda _c: None)
            info_msgs = []
            with mock.patch("war3py_studio.qt_ui.workbench_page.QFileDialog.getOpenFileName", return_value=(str(fbx_path), "")), \
                 mock.patch("war3py_studio.qt_ui.workbench_page.QMessageBox.information", side_effect=lambda _p, t, m: info_msgs.append((t, m))), \
                 mock.patch("war3py_studio.qt_ui.workbench_page.QMessageBox.critical", side_effect=AssertionError("unexpected error")):
                wb.import_gltf()

            self.assertEqual(len(info_msgs), 1)
            self.assertIn("paladin.glb", info_msgs[0][1])
            self.assertIn("VAT预检=通过", info_msgs[0][1])
            self.assertTrue((proj_dir / "assets" / "models" / "paladin.glb").is_file())
            meta = json.loads((proj_dir / "assets" / "models" / "paladin.glb.meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["converted_from"], "fbx")
            self.assertEqual(meta["summary"]["bones"], 2)
            self.assertTrue(meta["vat_check"]["vat_bake_ok"])

            # Verify War3PyMainWindow.import_gltf filter includes *.fbx and invokes fbx_importer cleanly
            fake_win = mock.Mock(spec=War3PyMainWindow)
            fake_win.cfg = cfg
            fake_win.workbench = wb
            win_msgs = []
            with mock.patch("war3py_studio.qt_ui.main_window.QFileDialog.getOpenFileName", return_value=(str(fbx_path), "")) as dlg_mock, \
                 mock.patch("war3py_studio.qt_ui.main_window.QMessageBox.information", side_effect=lambda _p, t, m: win_msgs.append((t, m))), \
                 mock.patch("war3py_studio.qt_ui.main_window.QMessageBox.critical", side_effect=AssertionError("unexpected error")):
                War3PyMainWindow.import_gltf(fake_win)
            self.assertIn("*.fbx", dlg_mock.call_args.kwargs.get("filter", ""))
            self.assertIn("*.glb", dlg_mock.call_args.kwargs.get("filter", ""))
            self.assertEqual(len(win_msgs), 1)
            self.assertIn("Attack_Slash", win_msgs[0][1])


if __name__ == "__main__":
    unittest.main()
