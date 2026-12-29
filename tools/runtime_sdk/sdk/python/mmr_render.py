"""U1/U2 cdecl SDK. Destroy resources before shutting down their engine."""
import ctypes as C
import json
import math
import os
import struct
import threading

BLEND_OPAQUE = 0
BLEND_ALPHA = 1
BLEND_ADDITIVE = 2
BLEND_PREMULTIPLIED = 3
BLEND_MULTIPLY = 4
CULL_BACK = 0
CULL_FRONT = 1
CULL_NONE = 2
ZTEST_LESS_EQUAL = 0
ZTEST_LESS = 1
ZTEST_GREATER = 2
ZTEST_ALWAYS = 3
ZTEST_EQUAL = 4
TEX_LINEAR = 0
TEX_SRGB = 1
TEX_GEN_MIPS = 2
TEX_EQUIRECT_CUBE = 4
RFLAG_CAST_SHADOWS = 1
RFLAG_RECEIVE_SHADOWS = 2
RFLAG_ALPHA_CUTOUT = 4
RFLAG_HIDE_WAR3_MESH = 8


def fnv1a32(name):
    h = 2166136261
    for byte in name.encode("utf-8"):
        h = ((h ^ byte) * 16777619) & 0xffffffff
    return h


def _text(value):
    data = os.fspath(value).encode("utf-8")
    if b"\0" in data or len(data) > 0xffffffff:
        raise ValueError("invalid C string")
    return data


def _float(value):
    value = C.c_float(value).value
    if not math.isfinite(value):
        raise ValueError("expected finite float32")
    return value


def _uint(value, maximum=0xffffffff):
    if not isinstance(value, int) or not 0 <= value <= maximum:
        raise ValueError("integer outside ABI range")
    return value


U, B = C.c_uint32, C.c_uint8


class RenderState(C.Structure):
    _fields_ = [("render_queue", U), ("blend_mode", B), ("cull_mode", B),
                ("z_write", B), ("z_test", B), ("flags", U)]

    def __init__(self, render_queue=2000, blend_mode=0, cull_mode=0,
                 z_write=1, z_test=0, flags=3):
        super().__init__(_uint(render_queue), _uint(blend_mode, 4),
                         _uint(cull_mode, 2), _uint(z_write, 1),
                         _uint(z_test, 4), _uint(flags))


I, F, S, P = C.c_int32, C.c_float, C.c_char_p, C.c_void_p


class _TableV2(C.Structure):
    _fields_ = [
        ("abi_version", U), ("struct_size", U),
        ("get_abi_version", C.CFUNCTYPE(U)),
        ("is_ready", C.CFUNCTYPE(I)),
        ("destroy_handle", C.CFUNCTYPE(I, U)),
        ("shader_find_builtin", C.CFUNCTYPE(U, S)),
        ("shader_create_from_source", C.CFUNCTYPE(U, S, S, U)),
        ("shader_create_from_file", C.CFUNCTYPE(U, S)),
        ("shader_reload", C.CFUNCTYPE(I, U, S, U)),
        ("shader_get_last_error", C.CFUNCTYPE(U, U, P, U)),
        ("shader_get_reflection_json", C.CFUNCTYPE(U, U, P, U)),
        ("texture_load", C.CFUNCTYPE(U, S, U)),
        ("texture_create_rgba", C.CFUNCTYPE(U, P, U, U, U)),
        ("material_create", C.CFUNCTYPE(U, U)),
        ("material_clone", C.CFUNCTYPE(U, U)),
        ("material_set_shader", C.CFUNCTYPE(I, U, U)),
        ("material_set_float", C.CFUNCTYPE(I, U, S, F)),
        ("material_set_vec4", C.CFUNCTYPE(I, U, S, F, F, F, F)),
        ("material_set_texture", C.CFUNCTYPE(I, U, S, U)),
        ("material_set_keyword", C.CFUNCTYPE(I, U, S, I)),
        ("material_set_state", C.CFUNCTYPE(I, U, P)),
        ("mpb_create", C.CFUNCTYPE(U)),
        ("mpb_clear", C.CFUNCTYPE(I, U)),
        ("mpb_set_float", C.CFUNCTYPE(I, U, S, F)),
        ("mpb_set_vec4", C.CFUNCTYPE(I, U, S, F, F, F, F)),
        ("mpb_set_texture", C.CFUNCTYPE(I, U, S, U)),
        ("submit_batch", C.CFUNCTYPE(I, P, U)),
        ("exec_json", C.CFUNCTYPE(I, S, P, U)),
        ("get_stats_json", C.CFUNCTYPE(U, P, U)),
        ("init_headless", C.CFUNCTYPE(I, I)),
        ("shutdown_headless", C.CFUNCTYPE(None)),
        ("mesh_find_primitive", C.CFUNCTYPE(U, S)),
        ("mesh_load_glb", C.CFUNCTYPE(U, S, F, F, I)),
        ("mesh_create_raw", C.CFUNCTYPE(U, P, U, P, U)),
        ("go_create", C.CFUNCTYPE(U, S)),
        ("go_set_active", C.CFUNCTYPE(I, U, I)),
        ("go_set_layer", C.CFUNCTYPE(I, U, U)),
        ("go_bind_war3_unit", C.CFUNCTYPE(I, U, U)),
        ("transform_set", C.CFUNCTYPE(I, U, P)),
        ("transform_get_world", C.CFUNCTYPE(I, U, P)),
        ("transform_set_parent", C.CFUNCTYPE(I, U, U, S)),
        ("renderer_set_mesh", C.CFUNCTYPE(I, U, U)),
        ("renderer_set_material", C.CFUNCTYPE(I, U, U, U)),
        ("renderer_set_mpb", C.CFUNCTYPE(I, U, U)),
        ("renderer_set_flags", C.CFUNCTYPE(I, U, U)),
        ("light_set", C.CFUNCTYPE(I, U, P)),
        ("light_remove", C.CFUNCTYPE(I, U)),
        ("animator_set_controller_json", C.CFUNCTYPE(I, U, S)),
        ("animator_set_float", C.CFUNCTYPE(I, U, S, F)),
        ("animator_set_bool", C.CFUNCTYPE(I, U, S, I)),
        ("animator_trigger", C.CFUNCTYPE(I, U, S)),
    ]


class _TableV3(C.Structure):
    _fields_ = _TableV2._fields_ + [
        ("shader_create_from_mmrs", C.CFUNCTYPE(U, S, P, U)),
        ("shader_reload_mmrs", C.CFUNCTYPE(I, U, P, U)),
    ]


class _TableV4(C.Structure):
    _fields_ = _TableV3._fields_ + [
        ("volume_create", C.CFUNCTYPE(U, S, I)),
        ("volume_set_bounds", C.CFUNCTYPE(I, U, P)),
        ("volume_set_profile_json", C.CFUNCTYPE(I, U, S)),
        ("volume_get_resolved_json", C.CFUNCTYPE(U, P, P, U)),
        ("feature_create", C.CFUNCTYPE(U, S, P)),
        ("feature_set_desc", C.CFUNCTYPE(I, U, P)),
        ("feature_set_enabled", C.CFUNCTYPE(I, U, I)),
        ("rt_create", C.CFUNCTYPE(U, U, U, U, I)),
        ("rt_get_texture", C.CFUNCTYPE(U, U)),
        ("rt_get_ui_tex_id", C.CFUNCTYPE(U, U)),
        ("camera_create", C.CFUNCTYPE(U, S)),
        ("camera_set_desc", C.CFUNCTYPE(I, U, P)),
        ("camera_set_target_rt", C.CFUNCTYPE(I, U, U)),
    ]


class _Table(C.Structure):
    _fields_ = _TableV4._fields_ + [
        ("particle_set_json", C.CFUNCTYPE(I, U, S)),
        ("particle_emit", C.CFUNCTYPE(I, U, U)),
        ("particle_clear", C.CFUNCTYPE(I, U)),
        ("trail_set_json", C.CFUNCTYPE(I, U, S)),
        ("trail_clear", C.CFUNCTYPE(I, U)),
        ("terrain_set_layer_json", C.CFUNCTYPE(I, U, S)),
        ("load_scene_json", C.CFUNCTYPE(U, S, P, U)),
        ("unload_scene", C.CFUNCTYPE(I, U)),
    ]


def _dispatch(get):
    # Only inspect the common prefix until the reported size covers the tail.
    get.argtypes = [U]
    get.restype = C.POINTER(_TableV2)
    ptr = get(5) or get(4) or get(3) or get(2)
    if not ptr:
        return None
    version = ptr.contents.abi_version
    layout = {2: _TableV2, 3: _TableV3, 4: _TableV4}.get(version, _Table)
    if version < 2 or ptr.contents.struct_size < C.sizeof(layout):
        return None
    table = C.cast(ptr, C.POINTER(layout)).contents
    if not all(getattr(table, field) for field, _ in layout._fields_):
        return None
    return table if table.get_abi_version() == version else None


_lock = threading.Lock()
_dll = _table = None
_CAP = 262144


def _api():
    if _table is None:
        RenderEngine.bind_dll()
    return _table


def _read(fn, *args):
    buf = C.create_string_buffer(_CAP)
    n = fn(*args, buf, _CAP)
    if n >= _CAP:
        raise BufferError("render response exceeds capacity")
    return buf.value.decode("utf-8", "replace")


class RenderEngine:
    @staticmethod
    def bind_dll(path=None):
        global _dll, _table
        with _lock:
            if _table is not None:
                if path is not None and os.path.normcase(os.path.abspath(path)) != os.path.normcase(_dll._name):
                    raise RuntimeError("engine already bound")
                return True
            names = [os.path.abspath(path)] if path is not None else [
                f"{os.getpid()}.dll", "mmr_engine.dll"]
            for name in names:
                try:
                    dll = C.CDLL(name)
                    get = dll.mmr_re_get_c_api_table
                except (OSError, AttributeError):
                    if path is not None:
                        raise
                    continue
                table = _dispatch(get)
                if table is not None:
                    _dll, _table = dll, table
                    return True
            raise OSError("render ABI 2 through 5 unavailable")

    @staticmethod
    def get_abi_version():
        return _api().get_abi_version()

    @staticmethod
    def is_ready():
        try:
            return _api().is_ready() > 0
        except OSError:
            return False

    @staticmethod
    def init_headless(allow_warp=True):
        return _api().init_headless(bool(allow_warp)) > 0

    @staticmethod
    def shutdown_headless():
        _api().shutdown_headless()

    @staticmethod
    def exec_json(payload):
        if not isinstance(payload, str):
            payload = json.dumps(payload, allow_nan=False)
        buf = C.create_string_buffer(_CAP)
        ret = _api().exec_json(_text(payload), buf, _CAP)
        if ret >= _CAP:
            raise RuntimeError("response buffer truncated")
        if ret <= 0:
            raise RuntimeError(buf.value.decode("utf-8", "replace"))
        return json.loads(buf.value)

    @staticmethod
    def stats():
        return json.loads(_read(_api().get_stats_json))


class _Resource:
    def __init__(self, handle):
        if not handle:
            raise RuntimeError(f"{type(self).__name__} creation failed")
        self.handle = handle

    def destroy(self):
        if not self.handle or _api().destroy_handle(self.handle) <= 0:
            return False
        self.handle = 0
        return True


class Shader(_Resource):
    @classmethod
    def builtin(cls, name):
        return cls(_api().shader_find_builtin(_text(name)))

    @classmethod
    def from_source(cls, name, hlsl):
        src = _text(hlsl)
        return cls(_api().shader_create_from_source(_text(name), src, len(src)))

    @classmethod
    def from_file(cls, path):
        return cls(_api().shader_create_from_file(_text(path)))

    @classmethod
    def from_mmrs(cls, name: str, mmrs_bytes: bytes | bytearray | memoryview) -> "Shader":
        api = _api()
        if api.abi_version < 3:
            raise RuntimeError("MMRS requires render ABI 3")
        data = memoryview(mmrs_bytes).tobytes()
        return cls(api.shader_create_from_mmrs(_text(name), data, _uint(len(data))))

    def reload_mmrs(self, mmrs_bytes: bytes | bytearray | memoryview) -> bool:
        api = _api()
        if api.abi_version < 3:
            return False
        data = memoryview(mmrs_bytes).tobytes()
        return api.shader_reload_mmrs(self.handle, data, _uint(len(data))) > 0

    def reload(self, hlsl=None):
        src = None if hlsl is None else _text(hlsl)
        return _api().shader_reload(self.handle, src, len(src or b"")) > 0

    def last_error(self):
        return _read(_api().shader_get_last_error, self.handle)

    def reflection(self):
        return json.loads(_read(_api().shader_get_reflection_json, self.handle))


class Texture(_Resource):
    @classmethod
    def load(cls, path, flags=TEX_SRGB | TEX_GEN_MIPS):
        return cls(_api().texture_load(_text(path), _uint(flags)))

    @classmethod
    def from_rgba(cls, rgba_bytes, width, height, flags=TEX_LINEAR):
        data = memoryview(rgba_bytes).tobytes()
        if not data or _uint(width) * _uint(height) * 4 != _uint(len(data)):
            raise ValueError("invalid RGBA dimensions")
        return cls(_api().texture_create_rgba(data, width, height, _uint(flags)))


class _Properties(_Resource):
    def set_float(self, prop, v):
        return getattr(_api(), self._prefix + "_set_float")(self.handle, _text(prop), _float(v)) > 0

    def set_vec4(self, prop, x, y, z, w):
        fn = getattr(_api(), self._prefix + "_set_vec4")
        return fn(self.handle, _text(prop), *map(_float, (x, y, z, w))) > 0

    def set_color(self, prop, r, g, b, a=1.0):
        return self.set_vec4(prop, r, g, b, a)

    def set_texture(self, prop, tex):
        fn = getattr(_api(), self._prefix + "_set_texture")
        return fn(self.handle, _text(prop), _handle(tex)) > 0


class Material(_Properties):
    _prefix = "material"

    def __init__(self, shader):
        super().__init__(_api().material_create(_handle(shader)))

    def clone(self):
        clone = Material.__new__(Material)
        _Resource.__init__(clone, _api().material_clone(self.handle))
        return clone

    def set_shader(self, sh):
        return _api().material_set_shader(self.handle, _handle(sh)) > 0

    def set_keyword(self, kw, enabled):
        return _api().material_set_keyword(self.handle, _text(kw), bool(enabled)) > 0

    def set_state(self, state):
        if not isinstance(state, RenderState):
            raise TypeError("expected RenderState")
        return _api().material_set_state(self.handle, C.byref(state)) > 0


class MaterialPropertyBlock(_Properties):
    _prefix = "mpb"

    def __init__(self):
        super().__init__(_api().mpb_create())

    def clear(self):
        return _api().mpb_clear(self.handle) > 0


class BatchBuilder:
    def __init__(self):
        self.data = bytearray()

    def _push(self, op, fmt, *args):
        self.data.extend(struct.pack("<HH" + fmt, op, struct.calcsize("<" + fmt), *args))
        return self

    def mat_set_float(self, target, prop, v):
        return self._push(1, "IIf", _handle(target), fnv1a32(prop), _float(v))

    def mat_set_vec4(self, target, prop, x, y, z, w):
        return self._push(2, "II4f", _handle(target), fnv1a32(prop), *map(_float, (x, y, z, w)))

    def mat_set_texture(self, target, prop, tex):
        return self._push(3, "III", _handle(target), fnv1a32(prop), _handle(tex))

    def mpb_set_float(self, target, prop, v):
        return self._push(4, "IIf", _handle(target), fnv1a32(prop), _float(v))

    def mpb_set_vec4(self, target, prop, x, y, z, w):
        return self._push(5, "II4f", _handle(target), fnv1a32(prop), *map(_float, (x, y, z, w)))

    def mpb_set_texture(self, target, prop, tex):
        return self._push(6, "III", _handle(target), fnv1a32(prop), _handle(tex))

    def mpb_clear(self, target):
        return self._push(7, "I", _handle(target))

    def flush(self):
        data = bytes(self.data)
        self.data.clear()
        return not data or _api().submit_batch(data, _uint(len(data))) > 0

    submit = flush

    def transform_set(self, go, pos, rot_quat, scale):
        t = Transform(pos, rot_quat, scale)
        return self._push(0x0100, "I10f", _handle(go), *t.pos, *t.rot_quat, *t.scale)

    def transform_pos(self, go, x, y, z):
        return self._push(0x0101, "I3f", _handle(go), *map(_float, (x, y, z)))

    def light_set(self, go, r, g, b, intensity, range):
        return self._push(0x0102, "I5f", _handle(go), *map(_float, (r, g, b, intensity, range)))

    def go_active(self, go, active):
        return self._push(0x0103, "II", _handle(go), int(bool(active)))

    go_set_active = go_active

    def anim_set_float(self, go, param_name, val):
        return self._push(0x0104, "IIf", _handle(go), fnv1a32(param_name), _float(val))

    def volume_weight(self, vol, weight):
        if not 0 <= weight <= 1:
            raise ValueError("volume weight outside [0, 1]")
        return self._push(CMD_VOLUME_WEIGHT, "If", _handle(vol), _float(weight))

    def feature_enabled(self, feat, enabled):
        return self._push(CMD_FEATURE_ENABLED, "II", _handle(feat), int(bool(enabled)))

    def camera_pose(self, cam, eye, target):
        return self._push(CMD_CAMERA_POSE, "I6f", _handle(cam), *_vector(eye, 3), *_vector(target, 3))

    def particle_emit(self, go, burst_count):
        return self._push(CMD_PARTICLE_EMIT, "II", _handle(go), _uint(burst_count))

    def trail_emitting(self, go, emitting):
        return self._push(CMD_TRAIL_EMITTING, "II", _handle(go), int(bool(emitting)))


LIGHT_DIRECTIONAL, LIGHT_POINT, LIGHT_SPOT = 0, 1, 2


def _vector(v, n):
    if len(v) != n:
        raise ValueError(f"expected {n} components")
    return (F * n)(*map(_float, v))


def euler_to_quat(rx_deg, ry_deg, rz_deg):
    """Apply X, then Y, then Z about fixed axes. Return xyzw."""
    x, y, z = (math.radians(_float(v)) / 2 for v in (rx_deg, ry_deg, rz_deg))
    a, b, c = map(math.cos, (x, y, z))
    i, j, k = map(math.sin, (x, y, z))
    return (i*b*c - a*j*k, a*j*c + i*b*k, a*b*k - i*j*c, a*b*c + i*j*k)


class Transform(C.Structure):
    _fields_ = [("pos", F * 3), ("rot_quat", F * 4), ("scale", F * 3)]
    euler_to_quat = staticmethod(euler_to_quat)

    def __init__(self, pos=(0, 0, 0), rot_quat=(0, 0, 0, 1), scale=(1, 1, 1)):
        super().__init__(_vector(pos, 3), _vector(rot_quat, 4), _vector(scale, 3))


class LightDesc(C.Structure):
    LIGHT_DIRECTIONAL, LIGHT_POINT, LIGHT_SPOT = 0, 1, 2
    _fields_ = [("type", U), ("color", F * 3), ("intensity", F), ("range", F),
                ("spot_inner_deg", F), ("spot_outer_deg", F), ("flags", U), ("culling_mask", U)]

    def __init__(self, type=1, color=(1, 1, 1), intensity=1.0, range=400.0,
                 spot_inner_deg=20.0, spot_outer_deg=35.0, flags=0, culling_mask=0xffffffff):
        super().__init__(_uint(type, 2), _vector(color, 3), _float(intensity), _float(range),
                         _float(spot_inner_deg), _float(spot_outer_deg), _uint(flags), _uint(culling_mask))
        if self.intensity < 0 or (self.type and self.range <= 0):
            raise ValueError("invalid light intensity or range")


class Mesh(_Resource):
    @classmethod
    def primitive(cls, name):
        return cls(_api().mesh_find_primitive(_text("MMR/Primitive/" + name.removeprefix("MMR/Primitive/"))))

    @classmethod
    def load_glb(cls, path, scale=100.0, yaw_deg=0.0, y_up_to_z_up=True):
        return cls(_api().mesh_load_glb(_text(path), _float(scale), _float(yaw_deg), bool(y_up_to_z_up)))

    @classmethod
    def create_raw(cls, verts_40b_bytes, vert_count, indices_u32_bytes, index_count):
        verts = memoryview(verts_40b_bytes).tobytes()
        indices = memoryview(indices_u32_bytes).tobytes()
        if (not verts or not indices or _uint(vert_count) * 40 != _uint(len(verts))
                or _uint(index_count) * 4 != _uint(len(indices))
                or any(i >= vert_count for i, in struct.iter_unpack("<I", indices))):
            raise ValueError("invalid vertex or index buffer")
        return cls(_api().mesh_create_raw(verts, vert_count, indices, index_count))


class GameObject(_Resource):
    def __init__(self, name="GameObject"):
        super().__init__(_api().go_create(_text(name)))

    @classmethod
    def from_war3_unit(cls, war3_unit_handle, name="War3Unit"):
        unit = _uint(war3_unit_handle)
        obj = cls(name)
        if not obj.bind_war3_unit(unit):
            obj.destroy()
            raise RuntimeError("unit binding failed")
        return obj

    def set_active(self, active):
        return _api().go_set_active(self.handle, bool(active)) > 0

    def set_layer(self, mask):
        return _api().go_set_layer(self.handle, _uint(mask)) > 0

    def bind_war3_unit(self, handle):
        return _api().go_bind_war3_unit(self.handle, _uint(handle)) > 0

    def set_transform(self, pos=(0, 0, 0), rot_quat=(0, 0, 0, 1), scale=(1, 1, 1)):
        tr = pos if isinstance(pos, Transform) else Transform(pos, rot_quat, scale)
        return _api().transform_set(self.handle, C.byref(tr)) > 0

    def set_position(self, x, y, z):
        return BatchBuilder().transform_pos(self, x, y, z).flush()

    def world_matrix(self):
        m = (F * 12)()
        if _api().transform_get_world(self.handle, m) <= 0:
            raise RuntimeError("world transform unavailable")
        return tuple(m)

    def set_parent(self, parent_go_or_none, bone_socket=None):
        parent = _handle(parent_go_or_none)
        socket = None if bone_socket is None else _text(bone_socket)
        return _api().transform_set_parent(self.handle, parent, socket) > 0

    def set_mesh(self, mesh):
        return _api().renderer_set_mesh(self.handle, _handle(mesh)) > 0

    def set_material(self, mat, slot=0):
        return _api().renderer_set_material(self.handle, _uint(slot), _handle(mat)) > 0

    def set_mpb(self, mpb):
        return _api().renderer_set_mpb(self.handle, _handle(mpb)) > 0

    def set_renderer_flags(self, flags):
        return _api().renderer_set_flags(self.handle, _uint(flags)) > 0

    def set_light(self, type=1, color=(1, 1, 1), intensity=1.0, range=400.0,
                  spot_inner_deg=20.0, spot_outer_deg=35.0, flags=0, culling_mask=0xffffffff):
        desc = type if isinstance(type, LightDesc) else LightDesc(
            type, color, intensity, range, spot_inner_deg, spot_outer_deg, flags, culling_mask)
        return _api().light_set(self.handle, C.byref(desc)) > 0

    def remove_light(self):
        return _api().light_remove(self.handle) > 0

    def set_animator_controller(self, dict_or_json):
        src = dict_or_json if isinstance(dict_or_json, str) else json.dumps(dict_or_json, allow_nan=False)
        return _api().animator_set_controller_json(self.handle, _text(src)) > 0

    def set_anim_float(self, name, val):
        return _api().animator_set_float(self.handle, _text(name), _float(val)) > 0

    def set_anim_bool(self, name, val):
        return _api().animator_set_bool(self.handle, _text(name), bool(val)) > 0

    def trigger_anim(self, name):
        return _api().animator_trigger(self.handle, _text(name)) > 0

    def set_particle_system(self, desc_or_none):
        return _v5().particle_set_json(self.handle, _descriptor_json(desc_or_none)) > 0

    def emit_particles(self, count):
        return _v5().particle_emit(self.handle, _uint(count)) > 0

    def clear_particles(self):
        return _v5().particle_clear(self.handle) > 0

    def set_trail_renderer(self, desc_or_none):
        return _v5().trail_set_json(self.handle, _descriptor_json(desc_or_none)) > 0

    def clear_trail(self):
        return _v5().trail_clear(self.handle) > 0


CMD_VOLUME_WEIGHT = 0x0200
CMD_FEATURE_ENABLED = 0x0201
CMD_CAMERA_POSE = 0x0202
CMD_PARTICLE_EMIT = 0x0300
CMD_TRAIL_EMITTING = 0x0301
VOLUME_GLOBAL = 0
VOLUME_BOX = 1
VOLUME_SPHERE = 2
INJECT_BEFORE_OPAQUES = 0
INJECT_AFTER_OPAQUES = 1
INJECT_BEFORE_TRANSPARENTS = 2
INJECT_BEFORE_POST_PROCESS = 3
INJECT_AFTER_POST_PROCESS = 4
FEATURE_FULLSCREEN_BLIT = 0
FEATURE_DRAW_OBJECTS = 1
RT_RGBA8 = 0
RT_RGBA16F = 1
RT_R11G11B10F = 2


def _v4():
    api = _api()
    if api.abi_version < 4:
        raise RuntimeError("U3 requires render ABI 4")
    return api


def _priority(value):
    if not isinstance(value, int) or not -(1 << 31) <= value < (1 << 31):
        raise ValueError("expected signed 32-bit priority")
    return value


def _handle(value):
    if value is None:
        return 0
    value = getattr(value, "handle", value)
    if isinstance(value, bool):
        raise TypeError("handle cannot be bool")
    return _uint(value)


def _desc(value, expected):
    if not isinstance(value, expected):
        raise TypeError(f"expected {expected.__name__}")
    return C.byref(value)


class VolumeBounds(C.Structure):
    _fields_ = [("shape", U), ("center", F * 3), ("half_extents", F * 3),
                ("blend_distance", F), ("priority", F), ("weight", F), ("enabled", U)]

    def __init__(self, shape=VOLUME_GLOBAL, center=(0, 0, 0), half_extents=(1, 1, 1),
                 blend_distance=0, priority=0, weight=1, enabled=True):
        super().__init__(_uint(shape, 2), _vector(center, 3), _vector(half_extents, 3),
                         _float(blend_distance), _float(priority), _float(weight), _uint(enabled, 1))
        if self.blend_distance < 0 or not 0 <= self.weight <= 1:
            raise ValueError("invalid blend distance or volume weight")


class FeatureDesc(C.Structure):
    _fields_ = [("injection", U), ("mode", U), ("priority", I), ("layer_mask", U),
                ("material", U), ("mpb", U), ("enabled", U)]

    def __init__(self, injection=INJECT_BEFORE_POST_PROCESS, mode=FEATURE_FULLSCREEN_BLIT,
                 priority=0, layer_mask=0xffffffff, material=None, mpb=None, enabled=True):
        super().__init__(_uint(injection, 4), _uint(mode, 1), _priority(priority), _uint(layer_mask),
                         _handle(material), _handle(mpb), _uint(enabled, 1))


class CameraDesc(C.Structure):
    _fields_ = [("eye", F * 3), ("target", F * 3), ("up", F * 3), ("fov_y_deg", F),
                ("near_z", F), ("far_z", F), ("ortho_size", F), ("clear_color", F * 4),
                ("clear_flags", U), ("culling_mask", U), ("priority", I), ("enabled", U),
                ("render_every_n_frames", U)]

    def __init__(self, eye=(0, -3, 0), target=(0, 0, 0), up=(0, 0, 1), fov_y_deg=60,
                 near_z=0.1, far_z=10000, ortho_size=0, clear_color=(0, 0, 0, 1),
                 clear_flags=3, culling_mask=0xffffffff, priority=0, enabled=True,
                 render_every_n_frames=1):
        super().__init__(_vector(eye, 3), _vector(target, 3), _vector(up, 3), _float(fov_y_deg),
                         _float(near_z), _float(far_z), _float(ortho_size), _vector(clear_color, 4),
                         _uint(clear_flags), _uint(culling_mask), _priority(priority),
                         _uint(enabled, 1), _uint(render_every_n_frames))
        if not 0 < self.near_z < self.far_z or self.ortho_size < 0 or not self.render_every_n_frames:
            raise ValueError("invalid camera projection or frame interval")


class Volume(_Resource):
    def __init__(self, name="Volume", is_global=True):
        super().__init__(_v4().volume_create(_text(name), bool(is_global)))

    def set_bounds(self, bounds):
        return _v4().volume_set_bounds(self.handle, _desc(bounds, VolumeBounds)) > 0

    def set_profile(self, profile):
        src = profile if isinstance(profile, str) else json.dumps(profile, allow_nan=False)
        return _v4().volume_set_profile_json(self.handle, _text(src)) > 0

    set_profile_json = set_profile

    @staticmethod
    def get_resolved(pos):
        return json.loads(_read(_v4().volume_get_resolved_json, _vector(pos, 3)))

    get_resolved_json = get_resolved


class RenderFeature(_Resource):
    def __init__(self, name="RenderFeature", desc=None):
        if desc is None:
            desc = FeatureDesc()
        super().__init__(_v4().feature_create(_text(name), _desc(desc, FeatureDesc)))

    def set_desc(self, desc):
        return _v4().feature_set_desc(self.handle, _desc(desc, FeatureDesc)) > 0

    def set_enabled(self, enabled):
        return _v4().feature_set_enabled(self.handle, bool(enabled)) > 0


class _BorrowedTexture(Texture):
    def destroy(self):
        return False


class RenderTexture(_Resource):
    def __init__(self, width, height, color_format=RT_RGBA8, has_depth=True):
        super().__init__(_v4().rt_create(_uint(width), _uint(height), _uint(color_format, 2), bool(has_depth)))

    def color_texture(self):
        """Borrow the color attachment until this render texture is destroyed."""
        return _BorrowedTexture(_v4().rt_get_texture(self.handle))

    def ui_tex_id(self):
        return _v4().rt_get_ui_tex_id(self.handle)


class Camera(_Resource):
    def __init__(self, name="Camera"):
        super().__init__(_v4().camera_create(_text(name)))

    def set_desc(self, desc):
        return _v4().camera_set_desc(self.handle, _desc(desc, CameraDesc)) > 0

    def set_target_rt(self, rt):
        return _v4().camera_set_target_rt(self.handle, _handle(rt)) > 0


def _v5():
    api = _api()
    if api.abi_version < 5:
        raise RuntimeError("U4 requires render ABI 5")
    return api


def _descriptor_json(value):
    if value is None:
        return None
    if isinstance(value, (str, os.PathLike)):
        return _text(value)
    return _text(json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":")))


class Terrain:
    @staticmethod
    def set_layer(index, desc_or_none):
        return _v5().terrain_set_layer_json(_uint(index), _descriptor_json(desc_or_none)) > 0

    @staticmethod
    def reset_all():
        return Terrain.set_layer(0xffffffff, None)


class LoadedScene:
    """The scene owns its handles. Inspect manifest['ok'] before using them."""
    def __init__(self, manifest):
        self.manifest = manifest
        self.scene_id = _uint(manifest["scene_id"]) if manifest["ok"] else 0
        self.named = manifest.get("named", {}) if self.scene_id else {}
        self.handles = manifest.get("handles", []) if self.scene_id else []

    def unload(self):
        if not self.scene_id or _v5().unload_scene(self.scene_id) <= 0:
            return False
        self.scene_id, self.named, self.handles = 0, {}, []
        return True


class Scene:
    @staticmethod
    def load(json_or_path):
        if json_or_path is None:
            raise TypeError("expected a scene document or path")
        # Loading mutates engine state. Never retry the call to size the output.
        buf = C.create_string_buffer(_CAP)
        ret = _v5().load_scene_json(_descriptor_json(json_or_path), buf, _CAP)
        if ret >= _CAP:
            raise RuntimeError("response buffer truncated")
        if not buf.value:
            raise RuntimeError("engine returned no scene manifest")
        return LoadedScene(json.loads(buf.value))
