-- Lua 5.5.1. JSON results remain UTF-8 strings for the host's decoder.
local raw = require("mmr.render_raw")
local M = {
    BLEND_OPAQUE = 0,
    BLEND_ALPHA = 1,
    BLEND_ADDITIVE = 2,
    BLEND_PREMULTIPLIED = 3,
    BLEND_MULTIPLY = 4,
    CULL_BACK = 0,
    CULL_FRONT = 1,
    CULL_NONE = 2,
    ZTEST_LESS_EQUAL = 0,
    ZTEST_LESS = 1,
    ZTEST_GREATER = 2,
    ZTEST_ALWAYS = 3,
    ZTEST_EQUAL = 4,
    TEX_LINEAR = 0,
    TEX_SRGB = 1,
    TEX_GEN_MIPS = 2,
    TEX_EQUIRECT_CUBE = 4,
    RFLAG_CAST_SHADOWS = 1,
    RFLAG_RECEIVE_SHADOWS = 2,
    RFLAG_ALPHA_CUTOUT = 4,
    RFLAG_HIDE_WAR3_MESH = 8,
}

function M.fnv1a32(name)
    local h = 2166136261
    for i = 1, #name do
        h = ((h ~ name:byte(i)) * 16777619) & 0xffffffff
    end
    return h
end

local function class(name)
    local t = {}
    t.__index = t
    M[name] = t
    return setmetatable(t, {__call = function(_, ...) return t.new(...) end})
end

local function default(v, fallback)
    if v == nil then return fallback end
    return v
end

local function integer(v, high, low)
    assert(type(v) == "number" and math.tointeger(v) and
           v >= (low or 0) and v <= (high or 0xffffffff), "integer outside ABI range")
    return v
end

local function handle(obj)
    if obj == nil then return 0 end
    if type(obj) == "table" then obj = obj.handle end
    return integer(obj)
end

local function scalar(v)
    assert(type(v) == "number" and v >= -3.4028234663852886e38 and
           v <= 3.4028234663852886e38, "invalid float32")
    return v
end

local function vector(v, n)
    assert(type(v) == "table" and #v == n, "invalid vector length")
    for i = 1, n do scalar(v[i]) end
    return v
end

local State = class("RenderState")
function State.new(queue, blend, cull, write, test, flags)
    return setmetatable({
        render_queue = integer(default(queue, 2000)), blend_mode = integer(default(blend, 0), 4),
        cull_mode = integer(default(cull, 0), 2), z_write = integer(default(write, 1), 1),
        z_test = integer(default(test, 0), 4), flags = integer(default(flags, 3))
    }, State)
end

M.RenderEngine = {
    bind_dll = raw.bind_dll,
    is_ready = raw.is_ready,
    init_headless = raw.init_headless,
    shutdown_headless = raw.shutdown_headless,
    stats = raw.get_stats_json,
    exec_json = function(payload)
        local result, ok = raw.exec_json(payload)
        assert(ok, result)
        return result
    end
}

local function wrap(t, handle)
    assert(handle and handle ~= 0, "render resource creation failed")
    return setmetatable({handle = handle}, t)
end

local function resource(name)
    local t = class(name)
    function t:destroy()
        if self.handle == 0 or not raw.destroy_handle(self.handle) then return false end
        self.handle = 0
        return true
    end
    return t
end

local Shader = resource("Shader")
function Shader.builtin(name) return wrap(Shader, raw.shader_find_builtin(name)) end
function Shader.from_source(name, hlsl)
    return wrap(Shader, raw.shader_create_from_source(name, hlsl))
end
function Shader.from_file(path) return wrap(Shader, raw.shader_create_from_file(path)) end
function Shader.from_mmrs(name, mmrs_bytes)
    local handle = raw.shader_create_from_mmrs(name, mmrs_bytes)
    if handle == 0 then return nil, "MMRS shader unavailable or invalid" end
    return wrap(Shader, handle)
end
function Shader:reload_mmrs(mmrs_bytes)
    return raw.shader_reload_mmrs(self.handle, mmrs_bytes)
end
function Shader:reload(hlsl) return raw.shader_reload(self.handle, hlsl) end
function Shader:last_error() return raw.shader_get_last_error(self.handle) end
function Shader:reflection() return raw.shader_get_reflection_json(self.handle) end

local Texture = resource("Texture")
function Texture.load(path, flags)
    return wrap(Texture, raw.texture_load(path, flags or (M.TEX_SRGB | M.TEX_GEN_MIPS)))
end
function Texture.from_rgba(data, width, height, flags)
    return wrap(Texture, raw.texture_create_rgba(data, width, height, flags or M.TEX_LINEAR))
end

local function properties(name, prefix)
    local t = resource(name)
    function t:set_float(prop, v)
        return raw[prefix .. "_set_float"](self.handle, prop, v)
    end
    function t:set_vec4(prop, x, y, z, w)
        return raw[prefix .. "_set_vec4"](self.handle, prop, x, y, z, w)
    end
    function t:set_color(prop, r, g, b, a)
        return self:set_vec4(prop, r, g, b, a or 1.0)
    end
    function t:set_texture(prop, tex)
        return raw[prefix .. "_set_texture"](self.handle, prop, handle(tex))
    end
    return t
end

local Material = properties("Material", "material")
function Material.new(shader) return wrap(Material, raw.material_create(handle(shader))) end
function Material:clone() return wrap(Material, raw.material_clone(self.handle)) end
function Material:set_shader(sh) return raw.material_set_shader(self.handle, handle(sh)) end
function Material:set_keyword(kw, enabled)
    return raw.material_set_keyword(self.handle, kw, enabled)
end
function Material:set_state(s)
    return raw.material_set_state(self.handle, s.render_queue, s.blend_mode,
        s.cull_mode, s.z_write, s.z_test, s.flags)
end

local Block = properties("MaterialPropertyBlock", "mpb")
function Block.new() return wrap(Block, raw.mpb_create()) end
function Block:clear() return raw.mpb_clear(self.handle) end

local Batch = class("BatchBuilder")
function Batch.new() return setmetatable({}, Batch) end

function Batch:mat_set_float(target, prop, v)
    self[#self+1] = string.pack("<HHI4I4f", 1, 12, handle(target), M.fnv1a32(prop), scalar(v))
    return self
end

function Batch:mat_set_vec4(target, prop, x, y, z, w)
    self[#self+1] = string.pack("<HHI4I4ffff", 2, 24, handle(target), M.fnv1a32(prop),
        scalar(x), scalar(y), scalar(z), scalar(w))
    return self
end

function Batch:mat_set_texture(target, prop, tex)
    self[#self+1] = string.pack("<HHI4I4I4", 3, 12, handle(target), M.fnv1a32(prop), handle(tex))
    return self
end

function Batch:mpb_set_float(target, prop, v)
    self[#self+1] = string.pack("<HHI4I4f", 4, 12, handle(target), M.fnv1a32(prop), scalar(v))
    return self
end

function Batch:mpb_set_vec4(target, prop, x, y, z, w)
    self[#self+1] = string.pack("<HHI4I4ffff", 5, 24, handle(target), M.fnv1a32(prop),
        scalar(x), scalar(y), scalar(z), scalar(w))
    return self
end

function Batch:mpb_set_texture(target, prop, tex)
    self[#self+1] = string.pack("<HHI4I4I4", 6, 12, handle(target), M.fnv1a32(prop), handle(tex))
    return self
end

function Batch:mpb_clear(target)
    self[#self+1] = string.pack("<HHI4", 7, 4, handle(target))
    return self
end

function Batch:flush()
    local data = table.concat(self)
    for i = #self, 1, -1 do self[i] = nil end
    return #data == 0 or raw.submit_batch(data)
end
Batch.submit = Batch.flush

M.LIGHT_DIRECTIONAL, M.LIGHT_POINT, M.LIGHT_SPOT = 0, 1, 2

local Mesh = resource("Mesh")
function Mesh.primitive(name)
    if not name:match("^MMR/Primitive/") then name = "MMR/Primitive/" .. name end
    return wrap(Mesh, raw.mesh_find_primitive(name))
end
function Mesh.load_glb(path, scale, yaw_deg, y_up_to_z_up)
    if y_up_to_z_up == nil then y_up_to_z_up = true end
    return wrap(Mesh, raw.mesh_load_glb(path, scale or 100, yaw_deg or 0, y_up_to_z_up))
end
function Mesh.create_raw(verts, vert_count, indices, index_count)
    return wrap(Mesh, raw.mesh_create_raw(verts, vert_count, indices, index_count))
end

-- Fixed-axis X, Y, Z rotations, returned in xyzw order.
function M.euler_to_quat(rx, ry, rz)
    local x, y, z = math.rad(rx)/2, math.rad(ry)/2, math.rad(rz)/2
    local a, b, c = math.cos(x), math.cos(y), math.cos(z)
    local i, j, k = math.sin(x), math.sin(y), math.sin(z)
    return {i*b*c - a*j*k, a*j*c + i*b*k, a*b*k - i*j*c, a*b*c + i*j*k}
end

local Transform = class("Transform")
Transform.euler_to_quat = M.euler_to_quat
function Transform.new(pos, rot_quat, scale)
    return setmetatable({pos = pos or {0,0,0}, rot_quat = rot_quat or {0,0,0,1},
                         scale = scale or {1,1,1}}, Transform)
end

local Light = class("LightDesc")
Light.LIGHT_DIRECTIONAL, Light.LIGHT_POINT, Light.LIGHT_SPOT = 0, 1, 2
function Light.new(kind, color, intensity, range, inner, outer, flags, mask)
    kind = integer(default(kind, 1), 2)
    intensity, range = scalar(default(intensity, 1)), scalar(default(range, 400))
    assert(intensity >= 0 and (kind == 0 or range > 0), "invalid light intensity or range")
    return setmetatable({type = kind, color = vector(default(color, {1,1,1}), 3),
        intensity = intensity, range = range, spot_inner_deg = scalar(default(inner, 20)),
        spot_outer_deg = scalar(default(outer, 35)), flags = integer(default(flags, 0)),
        culling_mask = integer(default(mask, 0xffffffff))}, Light)
end

function Batch:transform_set(go, pos, rot_quat, scale)
    local p = vector(default(pos, {0,0,0}), 3)
    local q = vector(default(rot_quat, {0,0,0,1}), 4)
    local s = vector(default(scale, {1,1,1}), 3)
    self[#self+1] = string.pack("<HHI4ffffffffff", 0x0100, 44, handle(go),
        scalar(p[1]), scalar(p[2]), scalar(p[3]), scalar(q[1]), scalar(q[2]),
        scalar(q[3]), scalar(q[4]), scalar(s[1]), scalar(s[2]), scalar(s[3]))
    return self
end
function Batch:transform_pos(go, x, y, z)
    self[#self+1] = string.pack("<HHI4fff", 0x0101, 16, handle(go), scalar(x), scalar(y), scalar(z))
    return self
end
function Batch:light_set(go, r, g, b, intensity, range)
    self[#self+1] = string.pack("<HHI4fffff", 0x0102, 24, handle(go),
        scalar(r), scalar(g), scalar(b), scalar(intensity), scalar(range))
    return self
end
function Batch:go_active(go, active)
    self[#self+1] = string.pack("<HHI4I4", 0x0103, 8, handle(go), active and active ~= 0 and 1 or 0)
    return self
end
Batch.go_set_active = Batch.go_active
function Batch:anim_set_float(go, name, val)
    self[#self+1] = string.pack("<HHI4I4f", 0x0104, 12, handle(go), M.fnv1a32(name), scalar(val))
    return self
end

local GO = resource("GameObject")
function GO.new(name) return wrap(GO, raw.go_create(name or "GameObject")) end
function GO.from_war3_unit(unit, name)
    assert(math.type(unit) == "integer" and unit >= 0 and unit <= 0xffffffff, "invalid unit")
    local go = GO.new(name or "War3Unit")
    if not go:bind_war3_unit(unit) then
        go:destroy()
        error("unit binding failed")
    end
    return go
end
function GO:set_active(active) return raw.go_set_active(self.handle, active) end
function GO:set_layer(mask) return raw.go_set_layer(self.handle, mask) end
function GO:bind_war3_unit(unit) return raw.go_bind_war3_unit(self.handle, unit) end
function GO:set_transform(pos, rot_quat, scale)
    local t = getmetatable(pos) == Transform and pos or Transform(pos, rot_quat, scale)
    local p, q, s = t.pos, t.rot_quat, t.scale
    return raw.transform_set(self.handle, p[1],p[2],p[3], q[1],q[2],q[3],q[4], s[1],s[2],s[3])
end
function GO:set_position(x, y, z) return Batch():transform_pos(self, x, y, z):flush() end
function GO:world_matrix() return raw.transform_get_world(self.handle) end
function GO:set_parent(parent, bone) return raw.transform_set_parent(self.handle, handle(parent), bone) end
function GO:set_mesh(mesh) return raw.renderer_set_mesh(self.handle, handle(mesh)) end
function GO:set_material(mat, slot) return raw.renderer_set_material(self.handle, slot or 0, handle(mat)) end
function GO:set_mpb(mpb) return raw.renderer_set_mpb(self.handle, handle(mpb)) end
function GO:set_renderer_flags(flags) return raw.renderer_set_flags(self.handle, flags) end
function GO:set_light(kind, ...)
    local d = getmetatable(kind) == Light and kind or Light(kind, ...)
    return raw.light_set(self.handle, d.type, d.color[1], d.color[2], d.color[3], d.intensity,
        d.range, d.spot_inner_deg, d.spot_outer_deg, d.flags, d.culling_mask)
end
function GO:remove_light() return raw.light_remove(self.handle) end

-- Plain string-keyed objects and dense arrays. Pass JSON directly for empty arrays.
local function encode(v, depth)
    assert(depth < 64, "controller nesting too deep")
    if type(v) == "string" then
        return '"' .. v:gsub('[%c"\\]', function(c) return ("\\u%04x"):format(c:byte()) end) .. '"'
    end
    if type(v) == "boolean" then return tostring(v) end
    if type(v) == "number" then
        assert(math.abs(v) < math.huge, "non-finite JSON number")
        return (tostring(v):gsub(",", "."))
    end
    assert(type(v) == "table", "unsupported controller value")
    local parts, n = {}, #v
    if n > 0 then
        for k in pairs(v) do
            assert(math.type(k) == "integer" and k >= 1 and k <= n, "invalid array key")
        end
        for i = 1, n do parts[i] = encode(v[i], depth+1) end
        return "[" .. table.concat(parts, ",") .. "]"
    end
    for k, item in pairs(v) do
        assert(type(k) == "string", "expected object key")
        parts[#parts+1] = encode(k, depth+1) .. ":" .. encode(item, depth+1)
    end
    return "{" .. table.concat(parts, ",") .. "}"
end

function GO:set_animator_controller(controller)
    local src = type(controller) == "string" and controller or encode(controller, 0)
    return raw.animator_set_controller_json(self.handle, src)
end
function GO:set_anim_float(name, val) return raw.animator_set_float(self.handle, name, val) end
function GO:set_anim_bool(name, val) return raw.animator_set_bool(self.handle, name, val) end
function GO:trigger_anim(name) return raw.animator_trigger(self.handle, name) end

M.CMD_VOLUME_WEIGHT = 0x0200
M.CMD_FEATURE_ENABLED = 0x0201
M.CMD_CAMERA_POSE = 0x0202
M.VOLUME_GLOBAL = 0
M.VOLUME_BOX = 1
M.VOLUME_SPHERE = 2
M.INJECT_BEFORE_OPAQUES = 0
M.INJECT_AFTER_OPAQUES = 1
M.INJECT_BEFORE_TRANSPARENTS = 2
M.INJECT_BEFORE_POST_PROCESS = 3
M.INJECT_AFTER_POST_PROCESS = 4
M.FEATURE_FULLSCREEN_BLIT = 0
M.FEATURE_DRAW_OBJECTS = 1
M.RT_RGBA8 = 0
M.RT_RGBA16F = 1
M.RT_R11G11B10F = 2

-- Descriptors accept a table of named fields or positional arguments in ABI order.
local function descriptor(name, keys, defaults, validate)
    local t = class(name)
    function t.new(...)
        local args = {...}
        local named = type(args[1]) == "table" and args[1][1] == nil and args[1]
        local d = defaults()
        for i, key in ipairs(keys) do
            local value = args[i]
            if named then value = named[key] end
            if value ~= nil then d[key] = value end
        end
        if type(d.enabled) ~= "boolean" then integer(d.enabled, 1) end
        validate(d)
        return setmetatable(d, t)
    end
    return t
end

local VolumeBounds = descriptor("VolumeBounds", {
    "shape", "center", "half_extents", "blend_distance", "priority", "weight", "enabled"
}, function()
    return {
        shape = M.VOLUME_GLOBAL,
        center = {0,0,0},
        half_extents = {1,1,1},
        blend_distance = 0,
        priority = 0,
        weight = 1,
        enabled = true,
    }
end, function(d)
    integer(d.shape, 2)
    vector(d.center, 3)
    vector(d.half_extents, 3)
    scalar(d.priority)
    assert(scalar(d.blend_distance) >= 0 and scalar(d.weight) >= 0 and d.weight <= 1,
           "invalid blend distance or volume weight")
end)

local FeatureDesc = descriptor("FeatureDesc", {
    "injection", "mode", "priority", "layer_mask", "material", "mpb", "enabled"
}, function()
    return {
        injection = M.INJECT_BEFORE_POST_PROCESS,
        mode = M.FEATURE_FULLSCREEN_BLIT,
        priority = 0,
        layer_mask = 0xffffffff,
        material = 0,
        mpb = 0,
        enabled = true,
    }
end, function(d)
    integer(d.injection, 4)
    integer(d.mode, 1)
    integer(d.priority, 0x7fffffff, -0x80000000)
    integer(d.layer_mask)
    handle(d.material)
    handle(d.mpb)
end)

local CameraDesc = descriptor("CameraDesc", {
    "eye", "target", "up", "fov_y_deg", "near_z", "far_z", "ortho_size", "clear_color", "clear_flags", "culling_mask", "priority", "enabled", "render_every_n_frames"
}, function()
    return {
        eye = {0,-3,0},
        target = {0,0,0},
        up = {0,0,1},
        fov_y_deg = 60,
        near_z = 0.1,
        far_z = 10000,
        ortho_size = 0,
        clear_color = {0,0,0,1},
        clear_flags = 3,
        culling_mask = 0xffffffff,
        priority = 0,
        enabled = true,
        render_every_n_frames = 1,
    }
end, function(d)
    vector(d.eye, 3)
    vector(d.target, 3)
    vector(d.up, 3)
    vector(d.clear_color, 4)
    scalar(d.fov_y_deg)
    integer(d.clear_flags)
    integer(d.culling_mask)
    integer(d.priority, 0x7fffffff, -0x80000000)
    integer(d.render_every_n_frames, 0xffffffff, 1)
    assert(scalar(d.near_z) > 0 and d.near_z < scalar(d.far_z) and scalar(d.ortho_size) >= 0,
           "invalid camera projection")
end)

local Volume = resource("Volume")
function Volume.new(name, is_global)
    if is_global == nil then is_global = true end
    return wrap(Volume, raw.volume_create(name or "Volume", is_global))
end
function Volume:set_bounds(bounds)
    local d = VolumeBounds(bounds)
    local c, e = d.center, d.half_extents
    return raw.volume_set_bounds(self.handle, d.shape, c[1],c[2],c[3], e[1],e[2],e[3],
        d.blend_distance, d.priority, d.weight, d.enabled)
end
function Volume:set_profile(profile)
    local src = type(profile) == "string" and profile or encode(profile, 0)
    return raw.volume_set_profile_json(self.handle, src)
end
Volume.set_profile_json = Volume.set_profile
function Volume.get_resolved(pos)
    return raw.volume_get_resolved_json(pos[1], pos[2], pos[3])
end
Volume.get_resolved_json = Volume.get_resolved

local function feature_args(desc)
    local d = FeatureDesc(desc)
    return d.injection, d.mode, d.priority, d.layer_mask, handle(d.material), handle(d.mpb), d.enabled
end
local Feature = resource("RenderFeature")
function Feature.new(name, desc)
    return wrap(Feature, raw.feature_create(name or "RenderFeature", feature_args(desc)))
end
function Feature:set_desc(desc) return raw.feature_set_desc(self.handle, feature_args(desc)) end
function Feature:set_enabled(enabled) return raw.feature_set_enabled(self.handle, enabled) end

local RT = resource("RenderTexture")
function RT.new(width, height, color_format, has_depth)
    if has_depth == nil then has_depth = true end
    return wrap(RT, raw.rt_create(width, height, color_format or M.RT_RGBA8, has_depth))
end
function RT:color_texture()
    -- The parent render texture owns this attachment.
    local tex = wrap(Texture, raw.rt_get_texture(self.handle))
    function tex:destroy() return false end
    return tex
end
function RT:ui_tex_id() return raw.rt_get_ui_tex_id(self.handle) end

local Camera = resource("Camera")
function Camera.new(name) return wrap(Camera, raw.camera_create(name or "Camera")) end
function Camera:set_desc(desc)
    local d = CameraDesc(desc)
    local e, t, u, c = d.eye, d.target, d.up, d.clear_color
    return raw.camera_set_desc(self.handle, e[1],e[2],e[3], t[1],t[2],t[3], u[1],u[2],u[3],
        d.fov_y_deg, d.near_z, d.far_z, d.ortho_size, c[1],c[2],c[3],c[4],
        d.clear_flags, d.culling_mask, d.priority, d.enabled, d.render_every_n_frames)
end
function Camera:set_target_rt(rt) return raw.camera_set_target_rt(self.handle, handle(rt)) end

function Batch:volume_weight(vol, weight)
    assert(scalar(weight) >= 0 and weight <= 1, "invalid volume weight")
    self[#self+1] = string.pack("<HHI4f", M.CMD_VOLUME_WEIGHT, 8, handle(vol), weight)
    return self
end
function Batch:feature_enabled(feat, enabled)
    self[#self+1] = string.pack("<HHI4I4", M.CMD_FEATURE_ENABLED, 8, handle(feat),
        enabled and enabled ~= 0 and 1 or 0)
    return self
end
function Batch:camera_pose(cam, eye, target)
    vector(eye, 3)
    vector(target, 3)
    self[#self+1] = string.pack("<HHI4ffffff", M.CMD_CAMERA_POSE, 28, handle(cam),
        scalar(eye[1]), scalar(eye[2]), scalar(eye[3]),
        scalar(target[1]), scalar(target[2]), scalar(target[3]))
    return self
end

M.CMD_PARTICLE_EMIT = 0x0300
M.CMD_TRAIL_EMITTING = 0x0301

local function descriptor_json(value)
    if value == nil or type(value) == "string" then return value end
    return encode(value, 0)
end

function GO:set_particle_system(desc)
    return raw.particle_set_json(self.handle, descriptor_json(desc))
end
function GO:emit_particles(count) return raw.particle_emit(self.handle, count) end
function GO:clear_particles() return raw.particle_clear(self.handle) end
function GO:set_trail_renderer(desc)
    return raw.trail_set_json(self.handle, descriptor_json(desc))
end
function GO:clear_trail() return raw.trail_clear(self.handle) end

function Batch:particle_emit(go, burst_count)
    self[#self+1] = string.pack("<HHI4I4", M.CMD_PARTICLE_EMIT, 8, handle(go), integer(burst_count))
    return self
end
function Batch:trail_emitting(go, emitting)
    self[#self+1] = string.pack("<HHI4I4", M.CMD_TRAIL_EMITTING, 8, handle(go),
        emitting and emitting ~= 0 and 1 or 0)
    return self
end

M.Terrain = {}
function M.Terrain.set_layer(index, desc)
    return raw.terrain_set_layer_json(index, descriptor_json(desc))
end
function M.Terrain.reset_all() return M.Terrain.set_layer(0xffffffff, nil) end

-- The static host need not supply a JSON library. Decode the manifest as data,
-- including escaped object names and nested handle lists.
local escapes = {['"']='"', ['\\']='\\', ['/']='/', b='\b', f='\f', n='\n', r='\r', t='\t'}
local json_null = {}
M.JSON_NULL = json_null
local function decode_manifest(src)
    local i = 1
    local function peek()
        i = assert(src:find("%S", i), "truncated scene manifest")
        return src:sub(i, i)
    end
    local function hex4()
        local h = src:sub(i, i+3)
        assert(h:match("^%x%x%x%x$"), "invalid Unicode escape")
        i = i + 4
        return tonumber(h, 16)
    end
    local function read_string()
        assert(peek() == '"', "expected JSON string")
        i = i + 1
        local parts = {}
        while true do
            local j = assert(src:find('["\\%c]', i), "unterminated JSON string")
            parts[#parts+1] = src:sub(i, j-1)
            i = j + 1
            if src:byte(j) == 34 then return table.concat(parts) end
            assert(src:byte(j) == 92, "control character in string")
            local esc = src:sub(i, i)
            i = i + 1
            if esc == "u" then
                local cp = hex4()
                if cp >= 0xd800 and cp <= 0xdbff then
                    assert(src:sub(i, i+1) == "\\u", "missing low surrogate")
                    i = i + 2
                    local low = hex4()
                    assert(low >= 0xdc00 and low <= 0xdfff, "invalid low surrogate")
                    cp = 0x10000 + (cp - 0xd800)*1024 + low - 0xdc00
                end
                assert(cp < 0xd800 or cp > 0xdfff, "invalid surrogate")
                parts[#parts+1] = utf8.char(cp)
            else
                parts[#parts+1] = assert(escapes[esc], "invalid string escape")
            end
        end
    end
    local function read(depth)
        assert(depth < 64, "scene manifest nesting too deep")
        local c = peek()
        if c == '"' then return read_string() end
        if c == "{" or c == "[" then
            local close = c == "{" and "}" or "]"
            local result = {}
            i = i + 1
            if peek() ~= close then
                while true do
                    local key = #result + 1
                    if c == "{" then
                        key = read_string()
                        assert(peek() == ":", "expected colon")
                        i = i + 1
                    end
                    local value = read(depth + 1)
                    -- Preserve array indices and omit null object fields.
                    if c == "{" and value == json_null then value = nil end
                    result[key] = value
                    if peek() == close then break end
                    assert(peek() == ",", "expected comma")
                    i = i + 1
                end
            end
            i = i + 1
            return result
        end
        local token = assert(src:match("^[^,%s%]}]+", i), "invalid JSON token")
        i = i + #token
        if token == "true" then return true end
        if token == "false" then return false end
        if token == "null" then return json_null end
        return assert(tonumber(token), "invalid JSON value")
    end
    local result = read(0)
    assert(not src:find("%S", i) and type(result) == "table" and type(result.ok) == "boolean", "invalid scene manifest")
    return result
end

local LoadedScene = {}
LoadedScene.__index = LoadedScene
M.LoadedScene = LoadedScene
function LoadedScene:unload()
    if self.scene_id == 0 or not raw.unload_scene(self.scene_id) then return false end
    self.scene_id, self.named, self.handles = 0, {}, {}
    return true
end

M.Scene = {}
function M.Scene.load(json_or_path)
    local manifest = decode_manifest(raw.load_scene_json(descriptor_json(json_or_path)))
    local id = manifest.ok and assert(manifest.scene_id, "missing scene ID") or 0
    return setmetatable({
        scene_id = id, manifest = manifest,
        named = manifest.ok and manifest.named or {},
        handles = manifest.ok and manifest.handles or {}
    }, LoadedScene)
end

return M
