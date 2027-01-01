"""Camera-dependent scene evaluation and context-local compatibility GL passes."""
from __future__ import annotations

import logging
import math
import time
from contextlib import suppress

import numpy as np
from OpenGL import GL

from war3py_studio.core.render_scene_doc import (
    P5_FIELDS, TONE_MAPPERS, VOLUME_DEFAULTS, VOLUME_ENUMS, VOLUME_FIELDS, volume_value,
)


def number(x, default=0., low=0., high=1e12):
    try:
        v = float(x)
        if math.isfinite(v):
            return min(high, max(low, v))
    except (TypeError, ValueError, OverflowError):
        pass
    return default


def vector(value, default):
    if not isinstance(value, (list, tuple, np.ndarray)) or getattr(value, "ndim", 1) == 0:
        return default
    return tuple(number(value[i], x, -1e12) if i < len(value) else x
                 for i, x in enumerate(default))


def unit_vector(xyz, fallback):
    length = math.hypot(*xyz)
    return tuple(c / length for c in xyz) if length > 1e-6 else fallback


DX11_SUN = unit_vector((-.56, -.62, .55), (0., 0., 1.))


def _quat_forward(value):
    if not isinstance(value, (tuple, list, np.ndarray)):
        return None
    try:
        if len(value) != 4:
            return None
        q = tuple(map(float, value))
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(map(math.isfinite, q)):
        return None
    # Scale first so even subnormal or very large finite inputs normalize safely.
    scale = max(map(abs, q))
    if not scale:
        return None
    x, y, z, w = unit_vector(tuple(c / scale for c in q), None)
    return (2*(x*z + y*w), 2*(y*z - x*w), 1 - 2*(x*x + y*y))


def directional_sun(light):
    """Convert emitted rays to world-to-sun. Euler order is X, then Y, then Z."""
    transform = light.get("transform")
    transform = transform if isinstance(transform, dict) else {}
    emit = vector(light.get("direction"), (0.,)*3)
    if math.hypot(*emit) <= 1e-6:
        emit = _quat_forward(transform.get("rot_quat", light.get("rot_quat")))
    if emit is None:
        rotation = transform.get("rot_euler_deg", light.get("rot_euler_deg"))
        x, y, z = map(math.radians, vector(rotation, (0.,)*3))
        sx, cx = math.sin(x), math.cos(x)
        sy, cy = math.sin(y), math.cos(y)
        sz, cz = math.sin(z), math.cos(z)
        emit = (cz*sy*cx + sz*sx, sz*sy*cx - cz*sx, cy*cx)
    x, y, z = unit_vector(emit, DX11_SUN)
    return unit_vector((-x, -y, max(.16, -z)), DX11_SUN)


def volume_weight(volume, eye):
    shape = str(volume.get("shape", "global")).lower()
    weight = number(volume.get("weight", 1), 1, 0, 1)
    if shape == "global" or volume.get("global"):
        return weight
    center = vector(volume.get("center", volume.get("position")), (0.,)*3)
    if shape == "sphere":
        distance = math.dist(eye, center) - number(volume.get("radius"))
    elif shape == "box":
        extent = vector(volume.get("half_extents"), (0.,)*3)
        distance = math.hypot(*(max(0., abs(a-b)-abs(r)) for a, b, r in zip(eye, center, extent)))
    else:
        return 0.
    if distance <= 0:
        return weight
    t = max(0., 1.-distance/max(1e-9, number(volume.get("blend_distance"))))
    return weight*t*t*(3.-2.*t)


def resolve_scene_volume_environment(gizmos, cam_xyz, lighting, custom_fog, lookdev_state) -> dict:
    """Blend global profiles first, then local overrides in increasing priority order."""
    scene = gizmos if isinstance(gizmos, dict) else {}
    look = lookdev_state if isinstance(lookdev_state, dict) else {}
    _, ambient, diffuse, sun, fog, start, end = lighting or (
        None, (.19,.25,.37), (1.,.86,.72), DX11_SUN, (.09,.12,.18,1.), 900., 4200.)
    # LookDev is normalized. Explicit scene densities are already per world unit.
    density = number(look.get("height_fog_density"), 0, 0, 1)*.001
    if custom_fog:
        fog, start, end = custom_fog[:3]
        if len(custom_fog) > 4:
            density = number(custom_fog[4])
    env = dict(fog_start=start, fog_end=end, fog_density=density,
               fog_color=vector(fog, (.09,.12,.18,1.)), fog_height_datum=0.,
               fog_height_falloff=.0028, fog_max_opacity=.68,
               water_clarity=1., water_wave_scale=1., water_foam_scale=1.,
               main_light_direction=tuple(sun[:3]), main_light_color=tuple(diffuse[:3]),
               main_light_intensity=1.6, sky_ambient=tuple(x*.5 for x in ambient[:3]),
               ground_ambient=tuple(x*.23 for x in ambient[:3]),
               exposure=1., contrast=1., color_tint=(1.,)*3, bloom_threshold=1.,
               bloom_intensity=.22, vignette_intensity=.2, tone_mapper="agx",
               mist_density=0., ember_intensity=0., rain_intensity=0., snow_intensity=0.)
    env.update(fsr_sharpness=.5, chromatic_aberration=0., flash_rgba=(0.,)*4)
    for key, default in VOLUME_DEFAULTS.items():
        env.setdefault(key, default)
    bounds = dict(fog_height_datum=(-1e12,1e12), fog_density=(0,1), fog_max_opacity=(0,.92),
                  water_clarity=(.1,4), water_wave_scale=(0,3), water_foam_scale=(0,3),
                  contrast=(0,4), exposure=(0,32), vignette_intensity=(0,1))
    name, lit = "", False
    layers = scene.get("terrain_layers") or []

    def blend(profile, weight):
        for key, old in env.items():
            if key not in profile:
                continue
            value = profile[key]
            if key in VOLUME_FIELDS:
                if profile is look and key == "tone_mapper" and isinstance(value, str):
                    env[key] = value.lower()
                    continue
                new = volume_value(key, value)
                if key not in VOLUME_ENUMS:
                    env[key] = new if weight == 1. else old+(new-old)*weight
                elif weight >= .5:
                    env[key] = TONE_MAPPERS[int(new)] if key == "tone_mapper" else new
            elif isinstance(old, tuple):
                env[key] = tuple(a+(b-a)*weight for a,b in zip(old, vector(value, old)))
            else:
                new = number(value, old, *bounds.get(key, (0.,1e12)))
                env[key] = old+(new-old)*weight

    blend(look, 1.)
    scene_name = str(scene.get("scene_name") or scene.get("name") or "")
    # Modern noon retains the map lighting tuple but replaces its sun with DX11_SUN.
    if scene_name or tuple(sun[:3]) == DX11_SUN:
        env.update(main_light_direction=DX11_SUN, main_light_color=(1.16, 1.04, .88),
                   main_light_intensity=1.66, sky_ambient=(.122, .130, .144),
                   ground_ambient=(.088, .076, .064), color_tint=(1.,)*3,
                   exposure=1.12, contrast=1., bloom_threshold=1.18,
                   bloom_intensity=.30, vignette_intensity=.32, tone_mapper="d4_neutral")
        if scene_name:
            env.update(fog_color=(.048, .056, .068, 1.), fog_density=.00017,
                       fog_start=920., fog_end=0.)
        elif not custom_fog:
            env.update(fog_color=(.058, .078, .105, 1.), fog_density=.00024,
                       fog_start=900., fog_end=0., mist_density=.44,
                       fog_height_datum=32., fog_height_falloff=.0042, fog_max_opacity=.84)
    for light in scene.get("lights") or ():
        if (isinstance(light, dict) and light.get("active", True) and light.get("enabled", True)
                and str(light.get("type", "")).lower() == "directional"):
            env["main_light_direction"] = directional_sun(light)
            env["main_light_color"] = vector(light.get("color"), env["main_light_color"])
            env["main_light_intensity"] = number(light.get("intensity"), env["main_light_intensity"])
            break
    base_sun = unit_vector(env["main_light_direction"], DX11_SUN)
    volumes = scene.get("volumes")
    active = [v for v in volumes if isinstance(v, dict) and v.get("enabled", True)
              and v.get("active", True)] if isinstance(volumes, (tuple,list)) else []
    def priority(v):
        local = not v.get("global") and str(v.get("shape","global")).lower() != "global"
        return local, number(v.get("priority"), 0, -1e12)

    # Legacy profiles had no sharpening pass, even though new profiles default to CAS.
    aa_explicit = False
    for v in sorted(active, key=priority):
        profile = v.get("profile")
        w = volume_weight(v, cam_xyz)
        if not w or not isinstance(profile, dict):
            continue
        blend(profile, w)
        aa_explicit |= "cas_sharpness" in profile or ("aa_mode" in profile and w >= .5)
        name = str(v.get("name") or v.get("id") or "")
        lit |= any(k in profile for k in ("main_light_direction","main_light_color",
                                         "main_light_intensity","sky_ambient","ground_ambient"))
        if w >= .5:
            layers = profile.get("terrain_layers", layers)
    env["main_light_direction"] = unit_vector(env["main_light_direction"], base_sun)
    for key in ("main_light_color", "sky_ambient", "ground_ambient"):
        env[key] = tuple(c*t for c, t in zip(env[key], env["color_tint"]))
    env.update(scene_name=scene_name, aa_explicit=aa_explicit,
               volume_name=name, volume_has_lighting=lit, terrain_layers=layers)
    return env


def layer_parameters(base, layers):
    p, tint = (a.copy() for a in base)
    if not isinstance(layers, (list, tuple, dict)):
        return p, tint
    entries = layers.items() if isinstance(layers, dict) else enumerate(layers or ())
    for index, layer in entries:
        if not isinstance(layer, dict) or not layer.get("enabled", True):
            continue
        i = int(number(layer.get("slice", layer.get("index", index)), -1, -1, 64))
        if not 0 <= i < 64:
            continue
        p[i,1] = number(layer.get("emissive_mode"), p[i,1])
        p[i,2] *= number(layer.get("wet_mul"), 1, 0, 8)
        p[i,3] = number(layer.get("pom_depth"), p[i,3], 0, .12)
        tint[i,:3] = vector(layer.get("tint"), tint[i,:3])
        tint[i,3] = number(layer.get("ridge_contrast"), tint[i,3])
    return p, tint


GRADE = """
uniform float u_exposure, u_contrast, u_mapper, u_temperature;
vec3 grade(vec3 x){
    x *= vec3(1.0) + vec3(0.18, 0.02, -0.20) * u_temperature;
    x = max(vec3(0.0), x * u_exposure);
    if(u_mapper > 2.5){
        float toe = min(min(x.r, x.g), x.b);
        toe = min(toe, 0.08);
        vec3 c = x - vec3(0.45 * (toe - 6.25 * toe * toe));
        float peak = max(max(c.r, c.g), c.b);
        float start = 0.76;
        if (peak > start) {
            float d = 1.0 - start;
            float shoulder = 1.0 - (d * d) / (peak - start + d);
            c *= shoulder / max(peak, 1e-5);
            float desat = 1.0 - 1.0 / (1.0 + 0.15 * (peak - shoulder));
            c = mix(c, vec3(shoulder), desat);
        }
        float y = dot(c, vec3(0.2126, 0.7152, 0.0722));
        float chroma = max(max(c.r, c.g), c.b) - min(min(c.r, c.g), c.b);
        vec3 tint = mix(vec3(0.965, 0.99, 1.03), vec3(1.05, 1.015, 0.955), smoothstep(0.075, 0.66, y));
        float tintMask = smoothstep(0.02, 0.14, y) * (1.0 - 0.55 * smoothstep(0.15, 0.65, chroma));
        vec3 graded = c * mix(vec3(1.0), tint, tintMask);
        graded *= (1.0 + 0.14 * (y - 0.20) * (1.0 - y));
        c = mix(c, graded, 0.94);
        if (abs(u_contrast - 1.0) > 1e-4)
            c = max(vec3(0.0), (c - 0.18) * u_contrast + 0.18);
        return c;
    }else if(u_mapper>1.5){
        x=(x*(2.51*x+0.03))/(x*(2.43*x+0.59)+0.14);
    }else{
        mat3 inset=mat3(.842479,.042328,.042375,.078434,.878469,.078434,.079223,.079166,.879143);
        mat3 outset=mat3(1.196879,-.052896,-.052972,-.098021,1.151903,-.098043,-.09903,-.098961,1.151073);
        x=clamp((log2(max(inset*x,vec3(1e-8)))+12.47393)/16.5,0.,1.);
        vec3 x2=x*x, x4=x2*x2;
        x=15.5*x4*x2-40.14*x4*x+31.96*x4-6.868*x2*x+.4298*x2+.1191*x-.00232;
        if(u_mapper>.5){
            x=pow(max(x,vec3(0.)),vec3(1.35));
            x=mix(vec3(dot(x,vec3(.2126,.7152,.0722))),x,1.4);
        }
        x=pow(max(outset*x,vec3(0.)),vec3(2.2));
    }
    return max(vec3(0.),(x-.18)*u_contrast+.18);
}
"""
SHADOW = """
uniform sampler2D u_shadow_map, u_shd;
uniform mat4 u_light_vp;
uniform vec4 u_shd_bounds;
uniform float u_shadow_step, u_hdr_output, u_csm_shadow_strength;
float visibility(vec3 pos){
    float vis=1.;
    if(u_shd_bounds.z>0.)
        vis-=texture2D(u_shd,(pos.xy-u_shd_bounds.xy)*u_shd_bounds.zw).a;
    if(u_shadow_step>0. && u_csm_shadow_strength>0.){
        vec3 q=(u_light_vp*vec4(pos,1.)).xyz*.5+.5;
        if(all(greaterThan(q,vec3(0.))) && all(lessThan(q,vec3(1.)))){
            float lit=0.;
            for(int i=0;i<2;i++) for(int j=0;j<2;j++)
                lit+=step(q.z-.0012,texture2D(u_shadow_map,q.xy+(vec2(i,j)-.5)*u_shadow_step).r);
            float edge=max(abs(q.x-.5),abs(q.y-.5));
            float realtime=mix(.18+.205*lit,1.,smoothstep(.44,.5,edge));
            vis=min(vis,mix(1.,realtime,u_csm_shadow_strength));
        }
    }
    return vis;
}
"""
GRADE_NAMES = ("u_mapper","u_exposure","u_contrast","u_temperature")
LIGHT_NAMES = GRADE_NAMES + ("u_csm_shadow_strength","u_shadow_map","u_light_vp","u_shadow_step","u_shd","u_shd_bounds",
                             "u_hdr_output","u_sun_color","u_sky_ambient","u_ground_ambient")


def upload_grade(u, env):
    mode = env.get("tone_mapper", 0.)
    mode = mode.lower() if isinstance(mode, str) else TONE_MAPPERS[int(volume_value("tone_mapper", mode))]
    for key in VOLUME_FIELDS:
        uniform = "u_" + key
        if u.get(uniform) is not None and u[uniform] >= 0:
            value = volume_value(key, env.get(key))
            if key == "aa_mode" and not env.get("aa_explicit", True):
                value = 0.
            GL.glUniform1f(u[uniform], value)
    mapper = 3.0 if mode == "d4_neutral" else 2.0 if "aces" in mode else float("punch" in mode)
    GL.glUniform1f(u["u_mapper"], mapper)
    GL.glUniform1f(u["u_exposure"], env["exposure"])
    GL.glUniform1f(u["u_contrast"], env["contrast"])
    if "u_mdx_fog_range" in u:
        GL.glUniform2f(u["u_mdx_fog_range"], env["fog_start"], env["fog_end"])


def bind(unit, texture):
    GL.glActiveTexture(GL.GL_TEXTURE0+unit)
    try:
        GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    finally:
        GL.glActiveTexture(GL.GL_TEXTURE0)


class Resources:
    def __init__(self):
        self.owned = []
        self.failed = False
        self.program = 0

    def own(self, handle, delete):
        if not handle:
            raise RuntimeError("GL allocation failed")
        self.owned.append((delete, int(handle)))
        return int(handle)

    def release(self):
        while self.owned:
            delete, handle = self.owned.pop()
            with suppress(Exception):
                delete(handle)
        self.program = 0
        self.failed = False

    def disable(self):
        logging.exception("Disabling optional GL pass %s", type(self).__name__)
        self.release()
        self.failed = True

    def target(self, w, h, fmt):
        f = self.own(GL.glGenFramebuffers(1), lambda i: GL.glDeleteFramebuffers(1,[i]))
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, f)
        t = self.own(GL.glGenTextures(1), lambda i: GL.glDeleteTextures([i]))
        bind(0,t)
        tex = GL.GL_TEXTURE_2D
        shadow = fmt == GL.GL_DEPTH_COMPONENT24
        for param in (GL.GL_TEXTURE_MIN_FILTER,GL.GL_TEXTURE_MAG_FILTER):
            GL.glTexParameteri(tex, param, GL.GL_NEAREST if shadow else GL.GL_LINEAR)
        for param in (GL.GL_TEXTURE_WRAP_S,GL.GL_TEXTURE_WRAP_T):
            GL.glTexParameteri(tex, param, GL.GL_CLAMP_TO_EDGE)
        GL.glTexImage2D(tex,0,fmt,w,h,0,GL.GL_DEPTH_COMPONENT if shadow else GL.GL_RGBA,
                        GL.GL_UNSIGNED_INT if shadow else GL.GL_FLOAT,None)
        GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT if shadow
                                  else GL.GL_COLOR_ATTACHMENT0,tex,t,0)
        if shadow:
            GL.glDrawBuffer(GL.GL_NONE)
            GL.glReadBuffer(GL.GL_NONE)
        if GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("incomplete framebuffer")
        bind(0,0)
        return f,t,w,h


class MdxLitShader(Resources):
    def initialize(self, compile_shader, vertex, lighting, effects, names):
        fragment = """#version 120
""" + lighting + """
uniform sampler2D u_base;
uniform float u_has_tex, u_unshaded, u_alpha_cutoff, u_opacity, u_emission;
uniform float u_unfogged, u_sphere_env, u_blend_mode;
uniform vec2 u_mdx_fog_range;
uniform mat3 u_view_to_world;
uniform vec4 u_unit_fx0, u_unit_fx1, u_unit_fx_color;
varying vec3 v_pos, v_norm;
varying vec2 v_uv;
void main(){
    vec4 albedo=gl_Color;
    vec3 n=safeDir(gl_FrontFacing?v_norm:-v_norm), v=safeDir(u_eye_pos-v_pos);
    vec2 uv=v_uv;
    if(u_sphere_env>.5){
        vec3 r=reflect(-v,n)*u_view_to_world+vec3(0.,0.,1.);
        uv=.5+.5*safeDir(r).xy;
    }
    if(u_has_tex>.5) albedo*=texture2D(u_base,uv);
    albedo.a*=u_opacity;
    if(albedo.a<=u_alpha_cutoff) discard;
    int bmode = int(u_blend_mode + 0.5);
    bool modulated = bmode == 5 || bmode == 6;
    bool unlitBlend = bmode == 2 && u_unshaded > 0.5;
    bool emissive = bmode == 3 || bmode == 4 || (bmode != 2 && u_emission > 0.5);
    float fogAlpha = 0.0;
    if ((modulated || emissive || unlitBlend) && u_unfogged <= 0.5) {
        float dist = distance(u_eye_pos, v_pos);
        float span = max(0.0, dist - u_mdx_fog_range.x);
        fogAlpha = 1.0 - exp(-span * max(0.0, u_fog_density));
        float width = u_mdx_fog_range.y - u_mdx_fog_range.x;
        if (width > 0.0)
            fogAlpha = max(fogAlpha, clamp(span / width, 0.0, 1.0));
    }
    if (modulated || emissive) {
        if (modulated) {
            gl_FragColor = vec4(mix(albedo.rgb, vec3(1.0), fogAlpha), albedo.a);
            return;
        }
        float boost = (bmode == 4 || bmode == 0) ? 1.55 : 1.85;
        vec3 glow = pow(max(albedo.rgb, vec3(0.0)), vec3(1.55)) * boost;
        glow *= 1.0 - 0.35 * fogAlpha;
        if (u_hdr_output <= 0.5) glow = pow(grade(glow), vec3(1.0 / 2.2));
        gl_FragColor = vec4(glow, albedo.a);
        return;
    }
    vec2 mr=vec2(.72,.04);
""" + effects + """
    if (unlitBlend) {
        // Straight alpha already blends against a fogged background.
        lit = base;
        lit *= 1.0 - 0.35 * fogAlpha;
        if (u_hdr_output <= 0.5) lit = pow(grade(lit), vec3(1.0 / 2.2));
        gl_FragColor = vec4(lit, albedo.a);
        return;
    }
    if(u_unshaded>.5) lit=base*(1.+2.*u_emission);
    else {
        float runeCyan = smoothstep(0.14, 0.58, min(albedo.b, albedo.g * 1.42) - albedo.r) * smoothstep(0.30, 0.86, albedo.b);
        float runeCore = smoothstep(0.62, 0.96, albedo.g) * smoothstep(0.74, 1.0, albedo.b);
        float runeAmber = smoothstep(0.82, 0.99, albedo.r) * smoothstep(0.42, 0.74, albedo.g) * smoothstep(0.25, 0.58, albedo.g - albedo.b);
        lit += base * (runeCyan * (2.05 + 1.20 * runeCore) + runeAmber * 2.15);
    }
    gl_FragColor=vec4(finishColor(lit,u_unfogged>.5?u_eye_pos:v_pos),albedo.a);
}
"""
        program,self.u = compile_shader(vertex,fragment,names+(
            "u_base","u_view_to_world","u_has_tex","u_unshaded","u_alpha_cutoff","u_opacity",
            "u_emission","u_unfogged","u_sphere_env","u_blend_mode","u_mdx_fog_range",
            "u_unit_fx0","u_unit_fx1","u_unit_fx_color"))
        if program:
            self.program = self.own(program,GL.glDeleteProgram)
        else:
            self.failed = True


class ShadowMapPass(Resources):
    size = 1024
    key = None

    def begin_shadow_pass(self, default_fbo, compile_shader, target, sun, radius, dirty):
        if self.failed:
            return False
        try:
            z = np.array(sun[:3],float)
            z /= max(np.linalg.norm(z),1e-8)
            x = np.cross([0,0,1] if abs(z[2]) < .98 else [0,1,0], z)
            x /= max(np.linalg.norm(x),1e-8)
            rotation = np.stack((x,np.cross(z,x),-z*.25))/radius
            vp = np.eye(4,dtype=np.float32)
            vp[:3,:3] = rotation
            vp[:3,3] = -rotation @ target
            vp[:2,3] = np.round(vp[:2,3]*self.size*.5)*2/self.size
            if self.program and not dirty and self.key == vp.tobytes():
                return False
            if not self.program:
                self.buffer = self.target(self.size,self.size,GL.GL_DEPTH_COMPONENT24)
                program,self.u = compile_shader("""#version 120
varying vec2 uv;
void main(){uv=gl_MultiTexCoord0.xy; gl_Position=ftransform();}
""","""#version 120
uniform sampler2D tex;
uniform float u_alpha_cutoff, u_has_tex;
varying vec2 uv;
void main(){
    if(u_has_tex>.5 && texture2D(tex,uv).a<=u_alpha_cutoff) discard;
    gl_FragColor=vec4(1.);
}
""", ("u_alpha_cutoff","u_has_tex"))
                self.program = self.own(program,GL.glDeleteProgram)
            self.light_vp = vp
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER,self.buffer[0])
            GL.glViewport(0,0,self.size,self.size)
            GL.glDepthMask(True)
            GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(2.,3.)
            return True
        except Exception:
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER,default_fbo)
            self.disable()
            return False

    def end_shadow_pass(self, default_fbo):
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER,default_fbo)
        self.key = self.light_vp.tobytes()

    def bind_shadow_texture(self, tex_unit):
        bind(tex_unit,self.buffer[1])


_SCREEN = """#version 120
varying vec2 uv;
void main(){uv=gl_Vertex.xy*.5+.5;gl_Position=gl_Vertex;}
"""
P4_SURFACE = """
uniform float u_cloud_shadow_strength, u_cloud_shadow_scale, u_cloud_shadow_speed;
uniform float u_ssgi_strength, u_water_caustics_strength, u_water_ripple_strength;
uniform float u_distortion_strength, u_preview_seconds;
float cloudLayer(vec2 q){
    return sin(q.x+sin(q.y))*cos(q.y+.6*sin(q.x));
}
vec3 p5Surface(vec2 p, vec3 c, vec3 pos, float depth){
    vec2 q = pos.xy*u_cloud_shadow_scale + vec2(1.,.43)*u_preview_seconds*u_cloud_shadow_speed;
    float clouds = cloudLayer(q)+.45*cloudLayer(q*2.13+vec2(1.2,3.7));
    c *= 1.-u_cloud_shadow_strength*smoothstep(-.55,1.,clouds);
    float nearFade = 1.-smoothstep(.985,1.,depth);
    if(u_ssgi_strength>0. && nearFade>0.){
        vec2 offsetUV = axis*vec2(3.,2.);
        vec3 bounce = .5*(texture2D(src,p+offsetUV).rgb+texture2D(src,p-offsetUV).rgb);
        vec3 tint = mix(vec3(.65,.82,1.),vec3(1.,.78,.54),smoothstep(-.1,.1,bounce.r-bounce.b));
        c += .12*u_ssgi_strength*nearFade*tint*clamp(bounce,0.,1.);
    }
    // Approximate shallow water from blue-green surfaces in the color buffer.
    float shallow = smoothstep(.02,.18,min(c.g,c.b)-c.r)*nearFade;
    if(shallow>0.){
        vec2 waves = sin(pos.xy*.041+u_preview_seconds*vec2(1.4,-1.1));
        vec2 shift = waves*axis*u_water_ripple_strength*u_distortion_strength;
        c += shallow*.45*(texture2D(src,p+shift).rgb-texture2D(src,p).rgb);
        float focus = 1.-smoothstep(.0,.26,abs(waves.x+waves.y));
        c += vec3(.18,.32,.36)*shallow*focus*u_water_caustics_strength;
    }
    return max(c,vec3(0.));
}
uniform float u_rain_puddle_strength, u_snow_cover_strength;
uniform float u_sscs_strength, u_local_shadow_strength, u_local_shadow_enabled;
vec3 p4World(vec2 p, float depth, mat4 invVP){
    vec4 h = invVP * vec4(vec3(p,depth)*2.-1.,1.);
    return h.xyz / max(h.w, .000001);
}
vec3 p4Surface(vec3 c, vec3 pos, vec3 dx, vec3 dy){
    vec3 n = cross(dx,dy);
    n *= inversesqrt(max(dot(n,n),1.e-16));
    float up = smoothstep(.55,.96,n.z);
    float shade = 1.-.16*u_sscs_strength-.18*u_local_shadow_strength*u_local_shadow_enabled;
    float ripple = sin(pos.x*.043+sin(pos.y*.035))*sin(pos.y*.027);
    float wet = up*u_rain_puddle_strength*smoothstep(-.65,.15,ripple);
    float glint = pow(max(0.,dot(n,normalize(vec3(.15,.12,1.)))),32.);
    c = mix(c,c*.68+vec3(.66,.81,1.)*glint*shade,wet);
    vec3 snow = vec3(.83,.91,1.)*shade*(.65+.35*clamp(dot(c,vec3(.3,.6,.1)),0.,1.));
    return mix(c,snow,up*u_snow_cover_strength);
}
"""

_POST = """#version 120
varying vec2 uv;
uniform sampler2D src, halfBlur, quarterBlur, classic, sceneDepth, classicDepth;
uniform vec2 axis;
uniform float threshold, gain, u_split_x, lineWidthPx, u_vignette_intensity;
uniform int passId;
uniform float u_grass_enabled, u_grass_density, u_grass_wind_strength, u_grass_blade_height;
uniform float u_ssr_enabled, u_ssr_strength, u_wind_phase;
uniform float u_lut_preset, u_lut_strength, u_cas_sharpness, u_radial_blur, u_aa_mode;
uniform float u_render_scale, u_fsr_enabled, u_fsr_sharpness, u_chromatic_aberration;
uniform vec4 u_flash_rgba;
uniform float u_froxel_fog_enabled, u_volumetric_fog_strength, u_volumetric_fog_density;
uniform float u_volumetric_fog_anisotropy, u_volumetric_fog_height_falloff, u_volumetric_fog_scatter_gain;
""" + GRADE + P4_SURFACE + """
const vec3 lumaWeights = vec3(.2126,.7152,.0722);
vec3 applyLut(vec3 c){
    if(u_lut_preset<.5 || u_lut_strength<=0.) return c;
    float lum=dot(c,lumaWeights);
    float shd=1.-smoothstep(.05,.45,lum);
    float hi=smoothstep(.45,.92,lum);
    float mid=max(0.,1.-shd-hi);
    vec3 f=c;
    if(u_lut_preset<1.5){
        f+=vec3(-.015,-.004,.022)*shd+vec3(.032,.012,-.024)*hi;
        f=mix(vec3(dot(f,lumaWeights)),f,vec3(1.06,1.04,1.05));
    }else if(u_lut_preset<2.5){
        f+=vec3(.038,-.022,.016)*shd+vec3(.024,-.018,-.028)*mid+vec3(.048,-.010,-.035)*hi;
    }else if(u_lut_preset<3.5){
        f+=vec3(-.026,.008,.042)*shd+vec3(-.018,.012,.036)*mid+vec3(.005,.016,.024)*hi;
    }else{
        f+=vec3(0.,0.,-.010)*shd+vec3(.022,.018,-.018)*mid+vec3(.036,.020,-.024)*hi;
        f=mix(vec3(dot(f,lumaWeights)),f,vec3(1.14,1.12,1.10));
    }
    return mix(c,clamp(f,0.,1.),u_lut_strength);
}
vec3 volumeFog(vec2 p, vec3 c){
    if(u_froxel_fog_enabled < .5 || u_volumetric_fog_strength <= 0. ||
       u_volumetric_fog_density <= 0.) return c;
    // Approximate path length and elevation without camera matrices in this pass.
    float z = texture2D(sceneDepth,clamp(p,vec2(0.),vec2(1.))).r;
    float pathLength = z / (1. + 128. * (1. - z));
    float height = 512. * clamp(p.y,0.,1.);
    float tau = pathLength * u_volumetric_fog_density * exp(-height * u_volumetric_fog_height_falloff);
    float opacity = 1. - exp(-tau * u_volumetric_fog_strength);
    float g = u_volumetric_fog_anisotropy;
    float mu = dot(normalize(vec3(p*2.-1.,1.)), normalize(vec3(.45,.6,1.)));
    float d = max(.0025, 1. + g*g - 2.*g*mu);
    float phase = min(4., (1.-g*g)/(d*sqrt(d)));
    vec3 scatter = vec3(.22,.30,.42) + vec3(.16,.13,.09)*phase;
    return mix(c, scatter*u_volumetric_fog_scatter_gain, opacity);
}
// Screen-space hints: approximate vegetation and wet surfaces without dry-ground mirror flips.
vec3 surfaceHints(vec2 p, vec3 c){
    float depth = texture2D(sceneDepth,p).r;
    if(depth >= 1.) return c;
    float puddleMask = 0.;
    if(u_rain_puddle_strength>0. || u_snow_cover_strength>0. ||
       u_cloud_shadow_strength>0. || u_ssgi_strength>0. || u_water_caustics_strength>0. ||
       u_water_ripple_strength*u_distortion_strength>0.){
        // The full-screen vertex shader writes clip coordinates directly,
        // leaving the compatibility camera matrices available for unprojection.
        mat4 invVP = gl_ModelViewProjectionMatrixInverse;
        vec2 px = p+vec2(axis.x,0.), py = p+vec2(0.,axis.y);
        vec3 pos = p4World(p,depth,invVP);
        vec3 dx = p4World(px,texture2D(sceneDepth,px).r,invVP)-pos;
        vec3 dy = p4World(py,texture2D(sceneDepth,py).r,invVP)-pos;
        c = p4Surface(c,pos,dx,dy);
        c = p5Surface(p,c,pos,depth);
        if(u_rain_puddle_strength>0.){
            vec3 n = cross(dx,dy);
            n *= inversesqrt(max(dot(n,n),1.e-16));
            float up = smoothstep(.75,.97,n.z);
            float ripple = sin(pos.x*.043+sin(pos.y*.035))*sin(pos.y*.027);
            puddleMask = up*u_rain_puddle_strength*smoothstep(-.15,.45,ripple);
        }
    }
    float green = smoothstep(.015,.16,c.g-max(c.r,c.b));
    if(u_grass_enabled>.5 && green>0. && u_grass_density>0.){
        vec2 cell = p * vec2(320.,90./u_grass_blade_height);
        float h = fract(cell.y);
        float wave = sin(p.x*32.+p.y*18.+u_wind_phase);
        float blade = abs(fract(cell.x+h*h*wave*.17*u_grass_wind_strength)-.5);
        float mask = 1.-smoothstep(.02,.26-.19*h,blade);
        c *= 1.+green*u_grass_density*(mask*.28-.07);
    }
    if(u_ssr_enabled>.5 && u_ssr_strength>0.){
        float nearFade = 1.-smoothstep(.985,1.,depth);
        float waterMask = smoothstep(.04,.20,min(c.g,c.b)-c.r)*nearFade;
        float wetMask = max(waterMask, puddleMask);
        if(wetMask>0.001){
            vec2 sampleUv = clamp(p+vec2(0.,.045),vec2(0.),vec2(1.));
            float sampleDepth = texture2D(sceneDepth,sampleUv).r;
            float localFade = smoothstep(-.01,.02,depth-sampleDepth+0.002)*(1.-smoothstep(.88,1.,p.y));
            vec3 refl = mix(texture2D(halfBlur,sampleUv).rgb,texture2D(quarterBlur,sampleUv).rgb,.5);
            c = mix(c,max(c,refl),clamp(wetMask*localFade*.18*u_ssr_strength,0.,.35));
        }
    }
    return c;
}
vec3 displayColor(vec2 p, vec3 c){
    if(u_radial_blur>0.){
        vec2 delta=(vec2(.5)-p)*(.025*u_radial_blur);
        for(int i=1;i<=4;i++) c+=texture2D(src,p+float(i)*delta).rgb;
        c*=.2;
    }
    if(gain>0.) c += (1.08 * max(0.0, gain)) *
        (0.6 * texture2D(halfBlur,p).rgb + 0.4 * texture2D(quarterBlur,p).rgb);
    c = grade(volumeFog(p,c));
    vec2 r = p * 2.0 - 1.0;
    c *= 1.0 - 0.18 * clamp(u_vignette_intensity, 0.0, 1.0) * smoothstep(0.22, 1.92, dot(r, r));
    c = pow(clamp(c, 0.0, 1.0), vec3(1.0 / 2.2));
    return applyLut(c);
}
vec3 neighbor(vec2 p){
    return displayColor(p,texture2D(src,p).rgb);
}
vec3 filterLdr(vec3 c){
    bool sharpen=(u_aa_mode==1. || u_aa_mode==3.) && u_cas_sharpness>.001;
    float boost=u_fsr_enabled*u_fsr_sharpness*(1.-u_render_scale);
    if(!sharpen && u_aa_mode<2. && boost<=0.) return c;
    vec3 a=neighbor(uv-vec2(axis.x,0.));
    vec3 b=neighbor(uv+vec2(axis.x,0.));
    vec3 d=neighbor(uv-vec2(0.,axis.y));
    vec3 e=neighbor(uv+vec2(0.,axis.y));
    vec3 lo=min(c,min(min(a,b),min(d,e)));
    vec3 hi=max(c,max(max(a,b),max(d,e)));
    vec3 avg=.25*(a+b+d+e);
    // Single-pass edge smoothing for the compatibility preview.
    if(u_aa_mode>=2.){
        vec2 gradient=abs(vec2(dot(a-b,lumaWeights),dot(d-e,lumaWeights)));
        float edge=smoothstep(.06,.28,max(gradient.x,gradient.y));
        vec3 along=gradient.x>gradient.y ? .5*(d+e) : .5*(a+b);
        c=mix(c,along,.4*edge);
    }
    if(sharpen){
        vec3 amp=sqrt(max(vec3(0.),min(lo,1.-hi)/max(hi,vec3(.0001))));
        c+=u_cas_sharpness*amp*(c-avg);
    }
    if(boost>0.) c=clamp(c+boost*(c-avg),lo,hi);
    return clamp(c,0.,1.);
}
void main(){
    vec3 c=texture2D(src,uv).rgb;
    gl_FragDepth=gl_FragCoord.z;
    if(passId==1){
        float t = max(0.0, threshold);
        float peak = max(max(c.r, c.g), c.b);
        float knee = max(0.0001, 0.67 * t);
        float soft = clamp(peak - t + knee, 0.0, 2.0 * knee);
        float energy = max(peak - t, (soft * soft) / (4.0 * knee));
        c *= min(energy, max(4.0, 8.0 * t)) / max(peak, 0.0001);
    }else if(passId==2){
        c*=.227027;
        c+=.316216*(texture2D(src,uv+axis*1.384615).rgb+texture2D(src,uv-axis*1.384615).rgb);
        c+=.070270*(texture2D(src,uv+axis*3.230769).rgb+texture2D(src,uv-axis*3.230769).rgb);
    }else{
        gl_FragDepth=texture2D(sceneDepth,uv).r;
        if(uv.x<u_split_x){
            c=texture2D(classic,uv).rgb;
            gl_FragDepth=texture2D(classicDepth,uv).r;
        }
        else{
            c=filterLdr(displayColor(uv,surfaceHints(uv,c)));
            if(u_chromatic_aberration>0.){
                vec2 shift=(uv-.5)*axis*4.*u_chromatic_aberration;
                c.r=neighbor(clamp(uv+shift,0.,1.)).r;
                c.b=neighbor(clamp(uv-shift,0.,1.)).b;
            }
            c=mix(c,u_flash_rgba.rgb,u_flash_rgba.a);
        }
        if(abs(uv.x-u_split_x)<lineWidthPx) c=vec3(1.,.89,.61);
    }
    gl_FragColor=vec4(c,1.);
}
"""


class HdrPostProcessPipeline(Resources):
    def scene_target(self, w, h, fmt):
        target = self.target(w, h, fmt)
        depth = self.own(GL.glGenTextures(1), lambda i: GL.glDeleteTextures([i]))
        bind(0, depth)
        tex = GL.GL_TEXTURE_2D
        for key in (GL.GL_TEXTURE_MIN_FILTER, GL.GL_TEXTURE_MAG_FILTER):
            GL.glTexParameteri(tex, key, GL.GL_NEAREST)
        GL.glTexImage2D(tex, 0, GL.GL_DEPTH_COMPONENT24, w, h, 0,
                        GL.GL_DEPTH_COMPONENT, GL.GL_UNSIGNED_INT, None)
        GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT, tex, depth, 0)
        bind(0, 0)
        if GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) != GL.GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("Scene depth attachment unavailable")
        return target, depth

    def prepare(self, default_fbo, size, split, compile_shader):
        if self.failed:
            return False
        if self.program and self.size == size and (not split or self.classic):
            return True
        for fmt in (GL.GL_RGBA16F, GL.GL_RGBA8):
            self.release()
            try:
                self.size = size
                w,h = size
                self.scene, self.depth = self.scene_target(w, h, fmt)
                self.classic = None
                if split:
                    self.classic, self.classic_depth = self.scene_target(w, h, GL.GL_RGBA8)
                self.levels = [[self.target(max(1,w//d),max(1,h//d),fmt) for _ in range(2)]
                               for d in (2,4)]
                program,self.u = compile_shader(_SCREEN,_POST,GRADE_NAMES+(
                    *("u_"+key for key in P5_FIELDS), "u_preview_seconds",
                    "u_rain_puddle_strength","u_snow_cover_strength","u_sscs_strength",
                    "u_local_shadow_strength","u_local_shadow_enabled",
                    "u_grass_enabled","u_grass_density","u_grass_wind_strength","u_grass_blade_height",
                    "u_ssr_enabled","u_ssr_strength","u_wind_phase",
                    "u_lut_preset","u_lut_strength","u_cas_sharpness","u_radial_blur","u_aa_mode",
                    "u_render_scale","u_fsr_enabled","u_fsr_sharpness","u_chromatic_aberration","u_flash_rgba",
                    "u_froxel_fog_enabled","u_volumetric_fog_strength","u_volumetric_fog_density",
                    "u_volumetric_fog_anisotropy","u_volumetric_fog_height_falloff","u_volumetric_fog_scatter_gain",
                    "src","halfBlur","quarterBlur","classic","sceneDepth","classicDepth","axis","passId",
                    "threshold","gain","u_split_x","lineWidthPx","u_vignette_intensity"))
                self.program = self.own(program,GL.glDeleteProgram)
                self.format = fmt
                return True
            except Exception:
                if fmt == GL.GL_RGBA8:
                    self.disable()
            finally:
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER,default_fbo)
        return False

    def composite(self, default_fbo, env, bloom, split):
        GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
        try:
            for cap in (GL.GL_BLEND,GL.GL_ALPHA_TEST,GL.GL_DEPTH_TEST,GL.GL_CULL_FACE,GL.GL_SCISSOR_TEST):
                GL.glDisable(cap)
            GL.glColorMask(True,True,True,True)
            GL.glUseProgram(self.program)
            u = self.u
            upload_grade(u,env)
            GL.glUniform1f(u["u_fsr_sharpness"], number(env.get("fsr_sharpness"), .5, 0., 1.))
            GL.glUniform1f(u["u_chromatic_aberration"], number(env.get("chromatic_aberration"), 0., 0., 1.))
            flash = vector(env.get("flash_rgba"), (0.,)*4)
            GL.glUniform4f(u["u_flash_rgba"], *(min(1., max(0., x)) for x in flash))
            if "u_preview_seconds" in u:
                GL.glUniform1f(u["u_preview_seconds"], time.monotonic() % 86400.)
            if "u_wind_phase" in u:
                GL.glUniform1f(u["u_wind_phase"], (time.monotonic()*2.) % math.tau)
            for i,key in enumerate(("src","halfBlur","quarterBlur","classic","sceneDepth","classicDepth")):
                GL.glUniform1i(u[key],i)
            GL.glUniform1f(u["threshold"],env["bloom_threshold"])
            GL.glUniform1f(u["gain"],env["bloom_intensity"] if bloom else 0)
            GL.glUniform1f(u["u_vignette_intensity"],env["vignette_intensity"])
            GL.glUniform1f(u["u_split_x"],split)
            GL.glUniform1f(u["lineWidthPx"],.8/self.size[0])

            def draw(dst, source, mode, dx=0, dy=0):
                f,_,w,h = dst
                GL.glBindFramebuffer(GL.GL_FRAMEBUFFER,f)
                GL.glViewport(0,0,w,h)
                bind(0,source)
                GL.glUniform2f(u["axis"],dx/w,dy/h)
                GL.glUniform1i(u["passId"],mode)
                GL.glBegin(GL.GL_TRIANGLES)
                GL.glVertex2f(-1,-1)
                GL.glVertex2f(3,-1)
                GL.glVertex2f(-1,3)
                GL.glEnd()

            if bloom:
                source = self.scene[1]
                for i,(a,b) in enumerate(self.levels):
                    if not i:
                        draw(a,source,1)
                        source = a[1]
                    draw(b,source,2,1,0)
                    draw(a,b[1],2,0,1)
                    source = a[1]
                    bind(i+1,source)
            if split >= 0:
                bind(3,self.classic[1])
                bind(5,self.classic_depth)
            bind(4,self.depth)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthFunc(GL.GL_ALWAYS)
            GL.glDepthMask(True)
            draw((default_fbo,None,*self.size),self.scene[1],0,1,1)
        finally:
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER,default_fbo)
            GL.glUseProgram(0)
            GL.glPopAttrib()
