extends SceneTree
# 零件 glb 匯入檢查。由 art/parts/verify.sh 複製到 build/parts_verify/ 的暫存專案裡執行，
# 不要放進 godot/ 正式專案。列出每個 glb 的節點、材質、尺寸、動畫，最後印出 PASS / FAIL。

const IDS := ["gear", "shaft", "scrap", "chain_gear", "flywheel", "worn_gear", "bell", "tuning_fork",
	"chime", "anchor", "rivet", "vise", "slider", "spring", "roller"]
const GEAR_LIKE := ["gear", "chain_gear", "worn_gear", "anchor"]
const ALLOWED_MATS := ["M_Brass", "M_Iron", "M_Steel", "M_Rust", "M_Wood", "M_Concrete", "M_Paper",
	"M_Glass", "M_Dark", "M_Emit_Fire", "M_Emit_Lamp"]

var problems: Array[String] = []


func _init() -> void:
	for id in IDS:
		_check(id)
	print("")
	if problems.is_empty():
		print("RESULT: PASS (%d parts)" % IDS.size())
	else:
		print("RESULT: FAIL")
		for p in problems:
			print("  - ", p)
	quit(0 if problems.is_empty() else 1)


func _check(id: String) -> void:
	var path := "res://parts/%s.glb" % id
	print("")
	print("== %s ==" % id)
	if not ResourceLoader.exists(path):
		problems.append("%s: 檔案不存在或沒有匯入" % id)
		return
	var packed := load(path) as PackedScene
	if packed == null:
		problems.append("%s: 載入失敗" % id)
		return
	var root := packed.instantiate() as Node3D
	var names: Array[String] = []
	var mats := {}
	var info := {"tris": 0, "aabb": AABB(), "has_aabb": false, "textures": 0}
	_walk(root, root, Transform3D.IDENTITY, 0, names, mats, info)
	var box: AABB = info["aabb"]
	print("  tris=%d  x=%.3f..%.3f  y=%.3f..%.3f  z=%.3f..%.3f" % [info["tris"], box.position.x, box.end.x,
		box.position.y, box.end.y, box.position.z, box.end.z])
	print("  materials: ", ", ".join(mats.keys()))
	for m in mats.keys():
		if not ALLOWED_MATS.has(m):
			problems.append("%s: 材質名稱不在規格內：%s" % [id, m])
	if info["textures"] > 0:
		problems.append("%s: 材質內嵌了貼圖" % id)
	if box.position.z < -0.001 or box.end.z > 0.351:
		problems.append("%s: 厚度超出 0~0.35（z=%.3f..%.3f）" % [id, box.position.z, box.end.z])
	if GEAR_LIKE.has(id) and not names.has("Rotor"):
		problems.append("%s: 齒輪類沒有 Rotor" % id)

	var ap := _find_player(root)
	if ap == null:
		problems.append("%s: 沒有 AnimationPlayer" % id)
		root.free()
		return
	var list := ap.get_animation_list()
	var track_sets := {}
	print("  animations: ", ", ".join(list))
	for want in ["run", "trigger"]:
		if not list.has(want):
			problems.append("%s: 缺少動畫 %s" % [id, want])
			continue
		var anim := ap.get_animation(want)
		var targets: Array[String] = []
		for t in anim.get_track_count():
			var kind := "?"
			match anim.track_get_type(t):
				Animation.TYPE_POSITION_3D: kind = "pos"
				Animation.TYPE_ROTATION_3D: kind = "rot"
				Animation.TYPE_SCALE_3D: kind = "scale"
			targets.append("%s:%s" % [anim.track_get_path(t), kind])
		targets.sort()
		track_sets[want] = ", ".join(targets)
		print("    %-7s length=%.3f loop=%d tracks=[%s]" % [want, anim.length, anim.loop_mode, track_sets[want]])
		if want == "run" and absf(anim.length - 2.0) > 0.01:
			problems.append("%s: run 長度不是 2.0 秒（%.3f）" % [id, anim.length])
		if want == "trigger" and (anim.length < 0.39 or anim.length > 0.61):
			problems.append("%s: trigger 長度不在 0.4~0.6 秒（%.3f）" % [id, anim.length])
		# 頭尾姿勢要一樣（run 要能接起來，trigger 要回到原本的姿勢）
		for t in anim.get_track_count():
			var n := anim.track_get_key_count(t)
			if n < 2:
				continue
			var a = anim.track_get_key_value(t, 0)
			var b = anim.track_get_key_value(t, n - 1)
			var diff := 0.0
			if a is Quaternion:
				diff = 1.0 - absf((a as Quaternion).dot(b as Quaternion))
			elif a is Vector3:
				diff = ((a as Vector3) - (b as Vector3)).length()
			if diff > 0.0005:
				problems.append("%s: %s 的軌道 %s 頭尾不一致（差 %.4f）" % [id, want, anim.track_get_path(t), diff])
			# 第一格要等於節點匯入後的靜止姿勢
			var target := root.get_node_or_null(anim.track_get_path(t)) as Node3D
			if target == null:
				problems.append("%s: %s 的軌道指到不存在的節點 %s" % [id, want, anim.track_get_path(t)])
				continue
			var rest_diff := 0.0
			match anim.track_get_type(t):
				Animation.TYPE_POSITION_3D: rest_diff = ((a as Vector3) - target.position).length()
				Animation.TYPE_ROTATION_3D: rest_diff = 1.0 - absf((a as Quaternion).dot(target.quaternion))
				Animation.TYPE_SCALE_3D: rest_diff = ((a as Vector3) - target.scale).length()
			if rest_diff > 0.0005:
				problems.append("%s: %s 的軌道 %s 第一格不是靜止姿勢（差 %.4f）" % [id, want, anim.track_get_path(t), rest_diff])
		if want == "run" and names.has("Rotor"):
			for t in anim.get_track_count():
				if str(anim.track_get_path(t)).begins_with("Rotor") and anim.track_get_type(t) == Animation.TYPE_ROTATION_3D:
					var q: Quaternion = anim.rotation_track_interpolate(t, 0.5)
					print("    Rotor at t=0.5s: axis=%s angle=%.1f deg" % [q.get_axis().snapped(Vector3(0.01, 0.01, 0.01)), rad_to_deg(q.get_angle())])
					if GEAR_LIKE.has(id) and (absf(absf(q.get_axis().z) - 1.0) > 0.01 or absf(rad_to_deg(q.get_angle()) - 90.0) > 1.0):
						problems.append("%s: Rotor 不是繞 Z 軸等速轉" % id)
	# run 和 trigger 要控制同一批軌道，切換動畫時才不會留下殘姿
	if track_sets.has("run") and track_sets.has("trigger") and track_sets["run"] != track_sets["trigger"]:
		problems.append("%s: run 和 trigger 的軌道不一致" % id)
	root.free()


func _walk(node: Node, root: Node, xf: Transform3D, depth: int, names: Array[String], mats: Dictionary, info: Dictionary) -> void:
	var local := xf
	if node is Node3D and node != root:
		local = xf * (node as Node3D).transform
	names.append(String(node.name))
	var extra := ""
	if node is MeshInstance3D:
		var mesh := (node as MeshInstance3D).mesh
		var surf: Array[String] = []
		for s in mesh.get_surface_count():
			var mat := mesh.surface_get_material(s)
			var mname := mat.resource_name if mat else "(none)"
			surf.append(mname)
			mats[mname] = true
			if mat is BaseMaterial3D and (mat as BaseMaterial3D).albedo_texture != null:
				info["textures"] += 1
			var arrays := mesh.surface_get_arrays(s)
			var idx = arrays[Mesh.ARRAY_INDEX]
			var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
			info["tris"] += (idx.size() if idx != null and idx.size() > 0 else verts.size()) / 3
			if arrays[Mesh.ARRAY_TEX_UV] == null:
				problems.append("%s: 沒有 UV" % node.name)
			for v in verts:
				var w := local * v
				if not info["has_aabb"]:
					info["aabb"] = AABB(w, Vector3.ZERO)
					info["has_aabb"] = true
				else:
					info["aabb"] = (info["aabb"] as AABB).expand(w)
		extra = "  surfaces=[%s]" % ", ".join(surf)
	var pos := ""
	if node is Node3D:
		var o := (node as Node3D).position
		pos = "  pos=(%.3f, %.3f, %.3f)" % [o.x, o.y, o.z]
	print("  %s%s (%s)%s%s" % ["  ".repeat(depth), node.name, node.get_class(), pos, extra])
	for c in node.get_children():
		_walk(c, root, local, depth + 1, names, mats, info)


func _find_player(node: Node) -> AnimationPlayer:
	if node is AnimationPlayer:
		return node
	for c in node.get_children():
		var r := _find_player(c)
		if r:
			return r
	return null
