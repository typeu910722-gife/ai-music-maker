"""高畫質 3D 的演員：讀 VRM 角色（有骨架、表情、嘴型），擺姿勢、走路、對嘴。在 Blender 裡使用，由 film3d.py 呼叫。
角色固定面向 -Y。姿勢用白話參數寫，見 POSES；角度單位都是度。"""
import json, math, os, shutil, struct, tempfile
import bpy
from mathutils import Matrix, Quaternion, Vector

X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))


def rot(axis, deg):
    return Matrix.Rotation(math.radians(deg), 3, axis)


def lerp(a, b, k):
    if isinstance(a, dict):
        return {q: lerp(a.get(q, b.get(q)), b.get(q, a.get(q)), k) for q in {*a, *b}}
    if isinstance(a, (list, tuple)):
        return [lerp(x, y, k) for x, y in zip(a, b)]
    return a + (b - a) * k


# 手臂 = [放下的角度（0 平舉，78 垂下）, 往前抬, 扭轉, 手肘彎, 手腕彎, 手指彎]；腳 = [左右, 前後(正=前), 抬高, 腳尖朝外]
# 身體 = hip [左右, 前後, 上下, 轉身, 側傾]、spine/head = [前彎, 側傾, 轉]
BASE = dict(hip=[0, 0, 0, 0, 0], spine=[0, 0, 0], head=[0, 0, 0], L=[76, 4, 0, 14, 0, 24], R=[76, 4, 0, 14, 0, 24], fl=[.085, 0, 0, 10], fr=[-.085, 0, 0, 10])
POSES = {
    "stand": {}, "relaxed": dict(hip=[.03, 0, -.012, 6, -2], spine=[2, 3, -4], head=[0, -3, -4], fl=[.12, .05, 0, 18], fr=[-.07, -.02, 0, 8], L=[72, 6, 0, 24, 0, 30], R=[76, 2, 0, 16, 0, 26]),
    "look_up": dict(spine=[-6, 0, 0], head=[-26, 4, 8]), "look_down": dict(spine=[7, 0, 0], head=[26, 0, 0], L=[78, 0, 0, 10, 0, 32], R=[78, 0, 0, 10, 0, 32]),
    "reach": dict(hip=[0, .05, -.015, -8, 0], spine=[7, 0, -8], head=[-4, 3, 4], R=[14, 62, 30, 14, -10, 6], L=[72, -8, 0, 20, 0, 26], fr=[-.08, .14, 0, 6], fl=[.10, -.12, 0, 22]),
    "open": dict(spine=[-9, 0, 0], head=[-14, 0, 0], L=[22, 20, -40, 18, -16, 4], R=[22, 20, -40, 18, -16, 4], fl=[.16, 0, 0, 20], fr=[-.16, 0, 0, 20], hip=[0, 0, -.02, 0, 0]),
    "chest": dict(spine=[5, 0, 4], head=[10, 3, 4], R=[62, 34, 40, 122, 4, 18], L=[74, 2, 0, 16, 0, 28], hip=[.02, 0, -.008, 4, 0]),
    "mic": dict(spine=[3, 2, 6], head=[-3, 5, 2], R=[58, 40, 34, 128, 0, 62], L=[60, 8, 0, 34, 0, 20], hip=[-.03, 0, -.012, -6, 2], fl=[.15, .03, 0, 20], fr=[-.08, 0, 0, 10]),
    "script": dict(spine=[5, 0, 0], head=[20, 0, 0], L=[60, 34, 20, 84, 10, 34], R=[64, 30, 20, 92, 10, 34]),
    "bow": dict(hip=[0, -.10, -.012, 0, 0], spine=[58, 0, 0], head=[18, 0, 0], R=[62, 30, 40, 112, 0, 14], L=[60, -26, 0, 26, 0, 14], fl=[.05, 0, 0, 12], fr=[-.05, 0, 0, 12]),
    "turn_away": dict(hip=[0, 0, 0, 150, 0], spine=[4, 0, 10], head=[10, 0, 14], fl=[-.09, -.02, 0, -150], fr=[.09, .02, 0, 170]),
    "sit": dict(hip=[0, -.10, -.40, 0, 0], spine=[12, 0, 0], head=[14, 0, 0], L=[60, 38, 0, 52, 0, 30], R=[60, 38, 0, 52, 0, 30], fl=[.14, .30, 0, 12], fr=[-.14, .24, 0, 10]),
    "crouch": dict(hip=[0, -.02, -.44, 0, 0], spine=[26, 0, 0], head=[-4, 0, 0], L=[56, 52, 0, 70, 0, 20], R=[56, 50, 0, 64, 0, 20], fl=[.13, .16, 0, 18], fr=[-.12, -.10, 0, 12]),
    "point": dict(hip=[.03, 0, -.015, 14, 0], spine=[-3, 3, 8], head=[-8, 0, 12], R=[8, 46, 0, 6, 0, 40], L=[52, -10, 0, 86, 0, 30], fl=[.18, .04, 0, 28], fr=[-.12, -.04, 0, 6]),
    "groove_l": dict(hip=[.055, 0, -.035, 10, -4], spine=[4, 6, -12], head=[2, -7, 8], L=[58, 18, 0, 78, 0, 46], R=[64, 6, 0, 54, 0, 42], fl=[.15, .04, 0, 22], fr=[-.12, -.02, .015, 18]),
    "groove_r": dict(hip=[-.055, 0, -.035, -10, 4], spine=[4, -6, 12], head=[2, 7, -8], L=[64, 6, 0, 54, 0, 42], R=[58, 18, 0, 78, 0, 46], fl=[.12, -.02, .015, 18], fr=[-.15, .04, 0, 22]),
    "switch": dict(spine=[-4, 0, -6], head=[-16, 0, -8], R=[-28, 30, 0, 20, 0, 40], L=[74, 2, 0, 14, 0, 26]),
    "tie": dict(spine=[3, 0, 0], head=[12, -4, 0], R=[60, 36, 40, 118, 0, 44], L=[60, 36, 40, 112, 0, 44]),
    "hand_face": dict(spine=[14, 0, 0], head=[24, 0, 0], R=[52, 52, 40, 134, 0, 16], L=[74, 4, 0, 20, 0, 34]),
}


def full(p):
    return {**BASE, **(POSES[p] if isinstance(p, str) else {**POSES.get(p.get("base", "stand"), {}), **{k: v for k, v in p.items() if k != "base"}})}


FACES = {"neutral": {}, "smile": dict(Fun=.75), "joy": dict(Joy=.9), "sad": dict(Sorrow=.85), "tender": dict(Fun=.35, Sorrow=.35), "act": dict(Fun=.45, Surprised=.12), "pain": dict(Sorrow=.75, Angry=.25), "surprise": dict(Surprised=.8), "closed": dict(Blink=1), "half": dict(Blink=.45, Sorrow=.3), "smile_closed": dict(Blink=1, Fun=.8)}


class Actor:
    def __init__(s, fn, outline=.0022):
        raw = open(fn, "rb").read(); n = struct.unpack("<I", raw[12:16])[0]
        s.meta = json.loads(raw[20:20 + n])
        t = os.path.join(tempfile.mkdtemp(), "a.glb"); shutil.copy(fn, t)
        old = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=t)
        new = [o for o in bpy.data.objects if o not in old]
        s.arm = next(o for o in new if o.type == "ARMATURE")
        s.mesh = [o for o in new if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)]
        for o in new:
            if o.type == "MESH" and o not in s.mesh:
                bpy.data.objects.remove(o)
        v = s.meta["extensions"]["VRM"]
        names = [x.get("name") for x in s.meta["nodes"]]
        s.b = {h["bone"]: names[h["node"]] for h in v["humanoid"]["humanBones"]}
        s.root = bpy.data.objects.new("actor", None); bpy.context.scene.collection.objects.link(s.root)
        top = s.arm
        while top.parent:
            top = top.parent
        top.parent = s.root
        bpy.context.view_layer.update()
        W = s.arm.matrix_world
        fwd = (W @ s.arm.data.bones[s.b["leftToes"]].head_local - W @ s.arm.data.bones[s.b["leftFoot"]].head_local) if "leftToes" in s.b else Vector((0, 1, 0))
        s.flip = Matrix.Rotation(math.pi, 4, "Z") if fwd.y > 0 else Matrix.Identity(4)
        top.matrix_world = s.flip @ top.matrix_world
        bpy.context.view_layer.update()
        s.W = s.arm.matrix_world.copy()                                                      # 站在原點、面向 -Y 時的骨架位置
        s.rest = {k: (s.W @ s.arm.data.bones[n].matrix_local) for k, n in s.b.items()}
        s.par = {}
        inv = {n: k for k, n in s.b.items()}
        for k, n in s.b.items():
            p = s.arm.data.bones[n].parent
            while p and p.name not in inv:
                p = p.parent
            s.par[k] = inv[p.name] if p else None
        s.order = sorted(s.b, key=lambda k: s.depth(k))
        for pb in s.arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
        s.sec = [pb for pb in s.arm.pose.bones if "Hair" in pb.name or "J_Sec" in pb.name]
        s.height = s.rest["head"].translation.z
        s.keys = {}
        for g in v["blendShapeMaster"]["blendShapeGroups"]:
            L = []
            for q in g.get("binds", []):
                me = s.meta["meshes"][q["mesh"]]["name"]
                for o in s.mesh:
                    if o.data.shape_keys and (o.data.name.startswith(me) or o.name.startswith(me) or len(s.mesh) == 1):
                        kb = o.data.shape_keys.key_blocks
                        if q["index"] + 1 < len(kb):
                            L.append((kb[q["index"] + 1], q["weight"] / 100))
            s.keys[g["name"]] = L
        s.toon(outline)

    def depth(s, k):
        n = 0
        while s.par.get(k):
            k = s.par[k]; n += 1
        return n

    # ---------- 動畫材質 ----------
    def toon(s, outline):
        for o in s.mesh:
            for sl in o.material_slots:
                m = sl.material
                if m.get("toon"):
                    continue
                m["toon"] = 1
                N, L = m.node_tree.nodes, m.node_tree.links
                tex = next((n for n in N if n.type == "TEX_IMAGE"), None)
                pr = next((n for n in N if n.type == "BSDF_PRINCIPLED"), None)
                src = next((p for p in s.meta["materials"] if m.name.startswith(p["name"])), {})
                f = src.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1, 1, 1, 1])
                mode = src.get("alphaMode", "OPAQUE")
                im = tex.image if tex else None
                N.clear()
                out = N.new("ShaderNodeOutputMaterial")
                T = N.new("ShaderNodeTexImage"); T.image = im
                mul = N.new("ShaderNodeMix"); mul.data_type = "RGBA"; mul.blend_type = "MULTIPLY"; mul.inputs[0].default_value = 1
                L.new(T.outputs[0], mul.inputs[6]); mul.inputs[7].default_value = (*f[:3], 1)
                col = mul.outputs[2]
                eye, skin, hair = "EYE" in m.name or "Eye" in m.name, "SKIN" in m.name, "HAIR" in m.name
                hi = "Highlight" in m.name
                d = N.new("ShaderNodeBsdfToon"); d.inputs["Size"].default_value = .72 if skin else .66; d.inputs["Smooth"].default_value = .30 if skin else .22
                L.new(col, d.inputs["Color"])
                soft = N.new("ShaderNodeBsdfDiffuse"); L.new(col, soft.inputs["Color"])
                a = N.new("ShaderNodeMixShader"); a.inputs[0].default_value = .45; L.new(d.outputs[0], a.inputs[1]); L.new(soft.outputs[0], a.inputs[2])
                e = N.new("ShaderNodeEmission"); L.new(col, e.inputs["Color"]); e.inputs["Strength"].default_value = 1.6 if hi else .30 if eye else .06 if skin else .035
                sh = N.new("ShaderNodeAddShader"); L.new(a.outputs[0], sh.inputs[0]); L.new(e.outputs[0], sh.inputs[1])
                if hair or "Shoes" in m.name or "Bottoms" in m.name:
                    g = N.new("ShaderNodeBsdfAnisotropic"); g.inputs["Roughness"].default_value = .32 if hair else .4; g.inputs["Color"].default_value = (.9, .95, 1, 1) if hair else (.5, .5, .55, 1)
                    q = N.new("ShaderNodeMixShader"); q.inputs[0].default_value = .16 if hair else .10; L.new(sh.outputs[0], q.inputs[1]); L.new(g.outputs[0], q.inputs[2]); sh = q
                if mode != "OPAQUE":
                    tr = N.new("ShaderNodeBsdfTransparent"); q = N.new("ShaderNodeMixShader"); L.new(tr.outputs[0], q.inputs[1]); L.new(sh.outputs[0], q.inputs[2])
                    al = T.outputs[1]
                    if mode == "MASK":
                        c = N.new("ShaderNodeMath"); c.operation = "GREATER_THAN"; c.inputs[1].default_value = src.get("alphaCutoff", .5); L.new(al, c.inputs[0]); al = c.outputs[0]
                    L.new(al, q.inputs[0]); sh = q
                L.new(sh.outputs[0], out.inputs[0])
                m.use_backface_culling = False
        if outline:                                                                         # 描邊：外擴一層、只看得到背面的黑殼
            k = bpy.data.materials.new("ink"); k.use_nodes = True
            N, L = k.node_tree.nodes, k.node_tree.links; N.clear()
            out, mx, g, t, e = N.new("ShaderNodeOutputMaterial"), N.new("ShaderNodeMixShader"), N.new("ShaderNodeNewGeometry"), N.new("ShaderNodeBsdfTransparent"), N.new("ShaderNodeEmission")
            e.inputs[0].default_value = (.012, .010, .022, 1); lp = N.new("ShaderNodeLightPath"); an = N.new("ShaderNodeMath"); an.operation = "MULTIPLY"
            iv = N.new("ShaderNodeMath"); iv.operation = "SUBTRACT"; iv.inputs[0].default_value = 1; L.new(g.outputs["Backfacing"], iv.inputs[1]); L.new(iv.outputs[0], an.inputs[0]); L.new(lp.outputs["Is Camera Ray"], an.inputs[1])
            L.new(an.outputs[0], mx.inputs[0]); L.new(t.outputs[0], mx.inputs[1]); L.new(e.outputs[0], mx.inputs[2]); L.new(mx.outputs[0], out.inputs[0])
            for o in s.mesh:
                n = len(o.material_slots)
                vg = o.vertex_groups.new(name="ink")                                        # 眼睛、睫毛、嘴不描邊
                keep = {v for p in o.data.polygons if not any(w in (o.material_slots[p.material_index].material.name) for w in ("EYE", "Eye", "Mouth", "Brow", "HairBack")) for v in p.vertices}
                vg.add(list(keep), 1.0, "REPLACE")
                for _ in range(n):
                    o.data.materials.append(k)
                q = o.modifiers.new("ink", "SOLIDIFY"); q.thickness = outline; q.offset = 1; q.use_flip_normals = True; q.use_rim = False; q.material_offset = n; q.vertex_group = "ink"; q.thickness_vertex_group = 0

    # ---------- 擺姿勢 ----------
    def apply(s, p, loc=(0, 0, 0), yaw=0, t=0.0, wind=.5, breath=1.0):
        """p 是 full() 過的姿勢。loc 是腳下的位置，yaw 是整個人轉向（度，正的是他的左邊）。"""
        G = {}
        hx, hy, hz, hyaw, hroll = p["hip"]
        br = math.sin(t * 1.9) * breath
        G["hips"] = rot(Z, hyaw) @ rot(Y, hroll)
        sp, hd = p["spine"], p["head"]
        chain = [k for k in ("spine", "chest", "upperChest") if k in s.b]
        cur = G["hips"]
        for k in chain:
            cur = cur @ rot(Z, sp[2] / len(chain)) @ rot(X, sp[0] / len(chain) + .5 * br) @ rot(Y, sp[1] / len(chain)); G[k] = cur
        for k, w in (("neck", .4), ("head", .6)):
            cur = cur @ rot(Z, hd[2] * w) @ rot(X, hd[0] * w - .3 * br) @ rot(Y, hd[1] * w); G[k] = cur
        body = G[chain[-1]]
        for side, q in (("left", 1), ("right", -1)):
            dn, fw, tw, el, wr, cu = p["L" if q > 0 else "R"]
            G[f"{side}Shoulder"] = body @ rot(Y, q * (max(0, dn) * .05 - max(0, 40 - dn) * .22)) @ rot(Z, -q * fw * .10)
            U = G[f"{side}Shoulder"] @ rot(X, -fw) @ rot(Y, q * (dn * 1.03 + br * .4)) @ rot(X, tw)
            G[f"{side}UpperArm"] = U
            F = U @ rot(Z, -q * el); G[f"{side}LowerArm"] = F
            H = F @ rot(Y, q * wr); G[f"{side}Hand"] = H
            for i, f in enumerate(("Index", "Middle", "Ring", "Little")):
                c = H
                for j, sg in enumerate(("Proximal", "Intermediate", "Distal")):
                    k = f"{side}{f}{sg}"
                    if k in s.b:
                        c = c @ rot(Y, q * cu * (.8 + .12 * i) * (1, 1.15, .8)[j]) @ (rot(Z, q * (i - 1.4) * -3.0) if j == 0 else Matrix.Identity(3)); G[k] = c
            c = H
            for j, sg in enumerate(("Proximal", "Intermediate", "Distal")):
                k = f"{side}Thumb{sg}"
                if k in s.b:
                    c = c @ rot(Z, -q * cu * .25) @ rot(Y, q * cu * .20); G[k] = c
        # 腳踩在地上：由腳的位置反推大腿和小腿
        HP = s.rest["hips"].translation
        hip = HP + Vector((hx, -hy, hz))
        for side, key, q in (("left", "fl", 1), ("right", "fr", -1)):
            a, k0, f0 = (s.rest[f"{side}{n}"].translation for n in ("UpperLeg", "LowerLeg", "Foot"))
            fx, ff, fz, toe = p[key]
            tgt = Vector((fx, f0.y - ff, f0.z + fz))
            A = hip + G["hips"] @ (a - HP)
            l1, l2 = (k0 - a).length, (f0 - k0).length
            d = tgt - A
            L = min(d.length, (l1 + l2) * .9995); d.normalize()
            yw = math.radians(q * toe)
            front = Vector((math.sin(yw), -math.cos(yw), 0))
            ca = max(-1, min(1, (l1 * l1 + L * L - l2 * l2) / (2 * l1 * L))); an = math.acos(ca)
            ax = d.cross(front); ax = ax.normalized() if ax.length > 1e-5 else X
            kd = Matrix.Rotation(an, 3, ax) @ d
            sd = (A + d * L - (A + kd * l1)).normalized()

            def frame(u, w):
                u = u.normalized(); e = u.cross(w).normalized(); return Matrix((u, e, u.cross(e))).transposed()
            G[f"{side}UpperLeg"] = frame(kd, front) @ frame(k0 - a, -Y).transposed()
            G[f"{side}LowerLeg"] = frame(sd, front) @ frame(f0 - k0, -Y).transposed()
            G[f"{side}Foot"] = rot(Z, q * toe) @ rot(X, max(0, fz) * 160)
            if f"{side}Toes" in s.b:
                G[f"{side}Toes"] = G[f"{side}Foot"]
        for k in s.order:
            if k not in G:
                G[k] = G.get(s.par[k], Matrix.Identity(3))
            loc_ = (G[s.par[k]].transposed() if s.par[k] in G else Matrix.Identity(3)) @ G[k]
            R = s.rest[k].to_3x3().normalized()
            pb = s.arm.pose.bones[s.b[k]]
            pb.rotation_quaternion = (R.transposed() @ loc_ @ R).to_quaternion()
            if k == "hips":
                pb.location = s.rest[k].to_3x3().inverted() @ (hip - HP)
        for i, pb in enumerate(s.sec):                                                      # 頭髮、衣角：風和慣性
            ph = i * .7
            w = wind * (3.2 * math.sin(t * 1.6 + ph) + 1.6 * math.sin(t * 3.3 + ph * 1.7))
            pb.rotation_quaternion = Quaternion((1, 0, 0), math.radians(w)) @ Quaternion((0, 0, 1), math.radians(w * .7))
        s.root.location = loc; s.root.rotation_euler = (0, 0, math.radians(yaw))

    def face(s, name, vowels=None, blink=0.0, look=None):
        w = dict(FACES[name]) if isinstance(name, str) else dict(name)
        w["Blink"] = max(w.get("Blink", 0), blink)
        for k, v in (vowels or {}).items():
            w[k] = v
        tot = {}
        for g, L in s.keys.items():
            for kb, x in L:
                tot[kb] = tot.get(kb, 0) + x * w.get(g, 0)
        for kb, x in tot.items():
            kb.value = max(0, min(1, x))

    def bone(s, k):
        return (s.arm.matrix_world @ s.arm.pose.bones[s.b[k]].matrix)


def walk(t, speed=1.0, stride=.30):
    """走路：回傳要蓋在姿勢上的參數和每秒前進的距離。speed 是每秒幾步。"""
    ph = t * speed * math.pi
    def foot(a):
        c = (a / (2 * math.pi)) % 1
        if c < .58:
            return stride * (1 - 2 * c / .58), 0
        k = (c - .58) / .42
        return stride * (-1 + 2 * (k * k * (3 - 2 * k))), .095 * math.sin(k * math.pi)
    (lf, lz), (rf, rz) = foot(ph), foot(ph + math.pi)
    s = math.cos(ph)
    p = dict(hip=[.012 * math.sin(ph), 0, -.028 + .012 * math.cos(2 * ph), -5 * s, 0], spine=[3, 0, 8 * s], fl=[.075, lf, lz, 6], fr=[-.075, rf, rz, 6], L=[76, -20 * s, 0, 18, 0, 28], R=[76, 20 * s, 0, 18, 0, 28])
    return p, stride * 2 * speed / 1.16
