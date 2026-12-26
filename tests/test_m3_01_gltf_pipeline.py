import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

from war3py_studio.core.gltf_importer import (
    MAX_BYTES,
    _reject_unsafe_uri,
    _safe_stem,
    extract_pbr_material_descriptors,
    import_glb_to_project,
    inspect_glb_bytes,
    inspect_glb_file,
)


def _pack_glb(doc: dict, blob: bytes) -> bytes:
    blob_padded = blob + b"\0" * ((4 - len(blob) % 4) % 4)
    raw = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    raw_padded = raw + b" " * ((4 - len(raw) % 4) % 4)
    total = 12 + 8 + len(raw_padded) + 8 + len(blob_padded)
    return (
        b"glTF"
        + struct.pack("<II", 2, total)
        + struct.pack("<II", len(raw_padded), 0x4E4F534A)
        + raw_padded
        + struct.pack("<II", len(blob_padded), 0x004E4942)
        + blob_padded
    )


def _skinned_animated_glb() -> bytes:
    pad_prefix = b"\x00" * 16
    positions = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 2, 0)
    indices = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
    times = struct.pack("<2f", 0.0, 1.0)
    trans = struct.pack("<6f", 0, 0, 0, 10, 0, 0)
    png_sig = b"\x89PNG\r\n\x1a\n"
    blob = pad_prefix + positions + indices + times + trans + png_sig
    pos_bv_len = len(pad_prefix) + len(positions)
    idx_off = pos_bv_len
    time_off = idx_off + len(indices)
    trans_off = time_off + len(times)
    img_off = trans_off + len(trans)
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": pos_bv_len},
            {"buffer": 0, "byteOffset": idx_off, "byteLength": 6},
            {"buffer": 0, "byteOffset": time_off, "byteLength": 8},
            {"buffer": 0, "byteOffset": trans_off, "byteLength": 24},
            {"buffer": 0, "byteOffset": img_off, "byteLength": len(png_sig)},
        ],
        "accessors": [
            {"bufferView": 0, "byteOffset": 16, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
            {"bufferView": 2, "componentType": 5126, "count": 2, "type": "SCALAR"},
            {"bufferView": 3, "componentType": 5126, "count": 2, "type": "VEC3"},
        ],
        "images": [{"bufferView": 4, "mimeType": "image/png"}],
        "textures": [{"source": 0}],
        "materials": [{"name": "hero", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "meshes": [{"name": "body", "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "skins": [{"joints": [0, 1]}],
        "nodes": [{"name": "root", "children": [1], "mesh": 0, "skin": 0}, {"name": "arm"}],
        "animations": [
            {
                "name": "Walk",
                "samplers": [{"input": 2, "output": 3}],
                "channels": [{"sampler": 0, "target": {"node": 1, "path": "translation"}}],
            }
        ],
    }
    return _pack_glb(doc, blob)


class TestM301GltfPipeline(unittest.TestCase):
    def test_extracts_all_pbr_texture_channels_with_bounded_bindings(self):
        asset = {
            "textures": [{"source": index} for index in range(4)],
            "materials": [{
                "name": "hero_pbr",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0, "texCoord": 1},
                    "metallicRoughnessTexture": {"index": 3, "texCoord": 2},
                    "baseColorFactor": [1.5, -0.25, 0.5, 2.0],
                    "metallicFactor": 2.0,
                    "roughnessFactor": -1.0,
                },
                "normalTexture": {"index": 1, "texCoord": 7, "scale": 9.0},
                "emissiveTexture": {"index": 2, "texCoord": 0},
                "emissiveFactor": [0.25, 0.5, 2.0],
            }],
        }
        descriptor = extract_pbr_material_descriptors(asset)[0]
        self.assertEqual(descriptor["albedo"]["texture_index"], 0)
        self.assertEqual(descriptor["albedo"]["texcoord"], 1)
        self.assertEqual(descriptor["normal"]["texture_index"], 1)
        self.assertEqual(descriptor["normal"]["texcoord"], 7)
        self.assertEqual(descriptor["metallic_roughness"]["texture_index"], 3)
        self.assertEqual(descriptor["metallic_roughness"]["texcoord"], 2)
        self.assertEqual(descriptor["emissive"]["texture_index"], 2)
        self.assertEqual(descriptor["emissive"]["factor"], [0.25, 0.5, 1.0])
        self.assertEqual(descriptor["normal"]["scale"], 4.0)
        self.assertEqual(descriptor["metallic_roughness"]["metallic_factor"], 1.0)
        self.assertEqual(descriptor["metallic_roughness"]["roughness_factor"], 0.0)

        invalid = {"textures": [{"source": 0}], "materials": [{
            "pbrMetallicRoughness": {"baseColorTexture": {"index": 99, "texCoord": 8}},
            "normalTexture": {"index": -1, "texCoord": -2},
        }]}
        bounded = extract_pbr_material_descriptors(invalid)[0]
        self.assertIsNone(bounded["albedo"]["texture_index"])
        self.assertEqual(bounded["albedo"]["texcoord"], 0)
        self.assertIsNone(bounded["normal"]["texture_index"])
        self.assertEqual(bounded["normal"]["texcoord"], 0)

    def test_inspect_skinned_animated_glb_with_nonzero_accessor_offset(self):
        s = inspect_glb_bytes(_skinned_animated_glb())
        self.assertEqual(s.meshes, 1)
        self.assertEqual(s.vertices, 3)
        self.assertEqual(s.triangles, 1)
        self.assertEqual(s.bones, 2)
        self.assertEqual(s.skins, 1)
        self.assertEqual(s.materials, 1)
        self.assertEqual(s.embedded_textures, 1)
        self.assertEqual(s.texture_mime_types, ["image/png"])
        self.assertEqual(s.animations, [{"name": "Walk", "duration_ms": 1000}])
        self.assertEqual(s.bounds_min, [0.0, 0.0, 0.0])
        self.assertEqual(s.bounds_max, [1.0, 2.0, 0.0])

    def test_import_glb_to_project_and_windows_reserved_names(self):
        # Windows reserved names must NEVER be emitted verbatim
        for bad_name in ("CON.glb", "NUL.glb", "AUX.glb", "PRN.glb", "COM1.glb", "LPT9.glb", "..con!!.glb"):
            stem = _safe_stem(bad_name)
            self.assertNotIn(stem.upper(), {"CON", "NUL", "AUX", "PRN", "COM1", "LPT9"})
            self.assertTrue(stem.startswith("model_"))

        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "hero..mesh!.glb"
            src.write_bytes(_skinned_animated_glb())
            proj = Path(td) / "proj"
            manifest = import_glb_to_project(src, proj)
            self.assertTrue((proj / "assets" / "models" / manifest["source"]).is_file())
            self.assertEqual(manifest["summary"]["animations"][0]["name"], "Walk")

    def test_reject_corrupt_traversal_alignment_antibomb_and_oversized_glb(self):
        good = _skinned_animated_glb()
        # Corrupt / truncated / wrong version
        with self.assertRaises(ValueError):
            inspect_glb_bytes(b"glTF" + b"\0" * 16)
        with self.assertRaises(ValueError):
            inspect_glb_bytes(good[:-1])
        with self.assertRaises(ValueError):
            inspect_glb_bytes(good.replace(b'"version":"2.0"', b'"version":"1.0"'))

        # Unaligned JSON chunk (27 bytes not multiple of 4)
        bad_js = b'{"asset":{"version":"2.0"}}'
        unaligned = b"glTF" + struct.pack("<II", 2, 12 + 8 + len(bad_js)) + struct.pack("<II", len(bad_js), 0x4E4F534A) + bad_js
        with self.assertRaises(ValueError):
            inspect_glb_bytes(unaligned)

        # URI traversal, leading whitespace, UNC, Windows drive-root, %2e%2e, NUL, reserved name
        for bad_uri in (
            "../../etc/passwd",
            " /etc/passwd",
            " //evil/share/a.png",
            "\\Windows\\win.ini",
            "a\\..\\..\\secret.png",
            "%2e%2e/%2e%2e/secret.png",
            "tex.png\x00.txt",
            "CON.png",
            "CON .png",
            "foo/CON .txt",
            "%20/etc/passwd",
            "%20//evil/share/a.png",
            "file:///C:/secret.bin",
            "http://evil.invalid/a.png",
        ):
            with self.assertRaises(ValueError, msg=f"failed to reject URI {bad_uri!r}"):
                _reject_unsafe_uri(bad_uri)

        # Dual bufferView + uri must still be rejected
        dual_img = _pack_glb(
            {
                "asset": {"version": "2.0"},
                "buffers": [{"byteLength": 8}],
                "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 8}],
                "images": [{"bufferView": 0, "uri": "../../etc/passwd", "mimeType": "image/png"}],
            },
            b"\x89PNG\r\n\x1a\n",
        )
        with self.assertRaises(ValueError):
            inspect_glb_bytes(dual_img)

        # Negative byteStride / stride < elem_size
        neg_stride = _pack_glb(
            {
                "asset": {"version": "2.0"},
                "buffers": [{"byteLength": 36}],
                "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36, "byteStride": -4}],
                "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"}],
                "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
            },
            b"\x00" * 36,
        )
        with self.assertRaises(ValueError):
            inspect_glb_bytes(neg_stride)

        # Non-monotonic animation timestamps (even when "max" is present!)
        non_mono = _pack_glb(
            {
                "asset": {"version": "2.0"},
                "buffers": [{"byteLength": 8}],
                "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 8}],
                "accessors": [{"bufferView": 0, "componentType": 5126, "count": 2, "type": "SCALAR", "max": [2.0]}],
                "animations": [{"name": "bad", "samplers": [{"input": 0, "output": 0}]}],
            },
            struct.pack("<2f", 2.0, 1.0),
        )
        with self.assertRaises(ValueError):
            inspect_glb_bytes(non_mono)

        # Out-of-bounds mesh indices & negative indices count
        oob_idx = _pack_glb(
            {
                "asset": {"version": "2.0"},
                "buffers": [{"byteLength": 44}],
                "bufferViews": [
                    {"buffer": 0, "byteOffset": 0, "byteLength": 36},
                    {"buffer": 0, "byteOffset": 36, "byteLength": 6},
                ],
                "accessors": [
                    {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
                    {"bufferView": 1, "componentType": 5123, "count": 3, "type": "SCALAR"},
                ],
                "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
            },
            struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0) + struct.pack("<3H", 0, 1, 99) + b"\x00\x00",
        )
        with self.assertRaises(ValueError):
            inspect_glb_bytes(oob_idx)

        # R2-M1: Unhashable list componentType on indices must raise ValueError (never TypeError!)
        bad_ctype = _pack_glb(
            {
                "asset": {"version": "2.0"},
                "buffers": [{"byteLength": 44}],
                "bufferViews": [
                    {"buffer": 0, "byteOffset": 0, "byteLength": 36},
                    {"buffer": 0, "byteOffset": 36, "byteLength": 6},
                ],
                "accessors": [
                    {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3"},
                    {"bufferView": 1, "componentType": [5123], "count": 3, "type": "SCALAR"},
                ],
                "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1}]}],
            },
            struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0) + struct.pack("<3H", 0, 1, 2) + b"\x00\x00",
        )
        with self.assertRaises(ValueError):
            inspect_glb_bytes(bad_ctype)

        # 64 MiB oversized file limit enforced via bounded read
        with tempfile.TemporaryDirectory() as td:
            huge = Path(td) / "huge.glb"
            with huge.open("wb") as fp:
                fp.write(b"glTF")
                fp.seek(MAX_BYTES + 16)
                fp.write(b"\x00")
            with self.assertRaises(ValueError):
                inspect_glb_file(huge)


if __name__ == "__main__":
    unittest.main()
