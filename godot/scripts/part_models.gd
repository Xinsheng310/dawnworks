extends RefCounted
## 零件的模型：載入模型、每個零件自己的材質、黑框、面板上的影子，以及發光、鏽蝕、選取、相位、轉動、得分動作。
## 由 world.gd 建立（world.parts）。素材的約定寫在 docs/asset_contract.md。

const World = preload("res://scripts/world.gd")
const Parts = preload("res://scripts/parts.gd")

const GLOW := Color(1.0, 0.42, 0.06)                  # 零件接上動力時發出的光
const GLOW_GAIN := 2.6                                # 發光是乘在零件自己的顏色上，要放大才夠亮
const OUTLINE_W := 0.03                               # 零件黑框的粗細
const GEAR_PHASE := deg_to_rad(15.0)                  # 相鄰兩格的齒輪差半個齒，才咬得起來
const PIN_PHASE := deg_to_rad(45.0)                   # 傳動軸的針輪：相鄰格的齒正對過來時，針要轉 45 度夾住它

var world: World
var _outline_mat: ShaderMaterial
var _outline_pick_mat: ShaderMaterial
var _shadow_mat: StandardMaterial3D
var _spinning := {}               # 正在轉的零件 → 轉速（正負是方向）
var _spin_time := 0.0             # 所有齒輪共用的時間，這樣轉起來才會一直咬合


func _init(owner_world: World) -> void:
	world = owner_world


## 讀節點上記的資料，沒有就回傳 null。（Godot 的 get_meta 在沒有資料時會報錯，就算給了預設值 null 也一樣。）
func _meta(node: Object, key: String) -> Variant:
	return node.get_meta(key) if node.has_meta(key) else null


## 每一幀：照共用的時間設定每個正在轉的零件轉到哪。
func update(delta: float) -> void:
	# 齒輪的轉動：不讓每個零件各播各的，而是照同一個時間算出「現在轉到哪」，相鄰的齒才會一直咬合。
	_spin_time += delta
	for node in _spinning.keys():
		if not is_instance_valid(node):
			_spinning.erase(node)
			continue
		var speed: float = _spinning[node]
		var runner := _meta(node, "run_player") as AnimationPlayer
		if runner == null:
			continue
		# 一圈的長度照動畫實際的長度（規格寫 2 秒，但匯出的檔案是 2.5 秒）。
		# 寫死 2 秒的話，每轉到 2 秒就跳回開頭，轉動看起來會一直重來。
		var cycle: float = node.get_meta("run_length", 2.0)
		var at := fposmod(_spin_time * absf(speed), cycle)
		runner.seek(at if speed > 0.0 else cycle - at, true)


func meshes(node: Node) -> Array[MeshInstance3D]:
	var list: Array[MeshInstance3D] = []
	if node.has_meta("extra"):
		return list
	if node is MeshInstance3D:
		list.append(node)
	for child in node.get_children():
		list.append_array(meshes(child))
	return list


## 每個零件有自己的一份材質（發光、鏽蝕都是一個一個調的）。顏色貼圖是模型裡帶的。回傳這些材質。
func own_materials(node: Node) -> Array:
	var copies := []
	for mesh in meshes(node):
		for s in mesh.mesh.get_surface_count():
			var source := mesh.mesh.surface_get_material(s) as StandardMaterial3D
			var m: StandardMaterial3D = source.duplicate() if source != null else StandardMaterial3D.new()
			m.metallic = 0.1
			m.roughness = 0.5
			m.emission_enabled = true       # 一直開著、不亮時強度 0：開關發光會變成另一個 shader，第一次點火時要重新編譯而卡住
			m.emission_energy_multiplier = 0.0
			m.emission = GLOW
			if m.albedo_texture != null:
				m.emission_texture = m.albedo_texture
				m.emission_operator = BaseMaterial3D.EMISSION_OP_MULTIPLY
			mesh.set_surface_override_material(s, m)
			copies.append(m)
	return copies


func _find_anim(node: Node) -> AnimationPlayer:
	for child in node.get_children():
		if child is AnimationPlayer:
			return child
		var deeper := _find_anim(child)
		if deeper != null:
			return deeper
	return null


## 載入一個零件模型，加上材質、黑框、動畫。回傳的節點帶著：mats、anim、run_player、phase、phase_axis。
func make_model(model: String) -> Node3D:
	var holder := Node3D.new()
	var path := "res://assets/parts/%s.glb" % model
	var body: Node3D
	if ResourceLoader.exists(path):
		body = (load(path) as PackedScene).instantiate()
	else:
		body = _placeholder_part(model)
	body.name = "Model"
	holder.add_child(body)
	holder.set_meta("mats", own_materials(body))
	_add_outline(body)
	# 動畫：trigger 用模型自己的播放器；run 另外用一個，由 _process 照共用的時間去設位置。
	var anim := _find_anim(body)
	if anim != null:
		holder.set_meta("anim", anim)
		# 匯入時每段動畫都被補上「別段動畫的節點停在原位」的軌道（只有一個關鍵影格）。
		# 不拿掉的話，trigger 和 run 同時播會互相蓋掉。動畫是所有同款零件共用的，清一次就好。
		for anim_name in anim.get_animation_list():
			var clip := anim.get_animation(anim_name)
			if clip.has_meta("cleaned"):
				continue
			clip.set_meta("cleaned", true)
			for t in range(clip.get_track_count() - 1, -1, -1):
				if clip.track_get_key_count(t) <= 1:
					clip.remove_track(t)
		if anim.has_animation("run"):
			var runner := AnimationPlayer.new()
			anim.get_parent().add_child(runner)
			runner.root_node = anim.root_node
			runner.add_animation_library("", anim.get_animation_library(""))
			runner.play("run")
			runner.pause()
			holder.set_meta("run_player", runner)
			holder.set_meta("run_length", anim.get_animation("run").length)
	var phase := body.find_child("Phase", true, false)
	if phase != null:
		holder.set_meta("phase", phase)       # 注意：把資料設成 null 等於刪掉它，所以沒有就不要設
	holder.set_meta("phase_axis", "x" if model == "shaft" else "z")
	holder.set_meta("glow", 0.0)
	world.to_front(holder)
	return holder


## 做出一個零件。回傳的節點帶著這些資料：part、mats（自己的材質）、anim（動畫播放器）。
func make_part(part: Dictionary) -> Node3D:
	var holder := make_model(Parts.DEFS[part.id].model)
	if part.id == "shaft_v":
		holder.get_node("Model").rotation.z = PI / 2.0
	holder.set_meta("part", part)
	# 落在面板上的影子（面板的光影是烤好的，零件的影子要另外補）。它在背景層，所以不會蓋到別的零件。
	var shadow := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2(1.7, 1.7)
	shadow.mesh = quad
	shadow.material_override = shadow_material()
	shadow.position = Vector3(0.0, -0.09, 0.006)
	shadow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	shadow.set_meta("extra", true)
	shadow.set_meta("back", true)
	shadow.layers = World.BACK
	shadow.visible = false
	shadow.name = "Shadow"
	holder.add_child(shadow)
	# 變體的標記：掛在格子右下角的小牌子。
	if str(part.variant) != "":
		var badge_path := "res://assets/parts/badge_%s.glb" % part.variant
		if ResourceLoader.exists(badge_path):
			var badge := (load(badge_path) as PackedScene).instantiate() as Node3D
			badge.position = Vector3(0.45, -0.45, 0.0)
			holder.add_child(badge)
			own_materials(badge)
			badge.set_meta("extra", true)
			world.to_front(badge)
	return holder


func shadow_material() -> StandardMaterial3D:
	if _shadow_mat == null:
		var gradient := Gradient.new()
		gradient.set_color(0, Color(0.42, 0.42, 0.42))
		gradient.set_color(1, Color(1.0, 1.0, 1.0))
		gradient.set_offset(0, 0.45)
		gradient.set_offset(1, 1.0)
		var tex := GradientTexture2D.new()
		tex.gradient = gradient
		tex.fill = GradientTexture2D.FILL_RADIAL
		tex.fill_from = Vector2(0.5, 0.5)
		tex.fill_to = Vector2(1.0, 0.5)
		tex.width = 64
		tex.height = 64
		_shadow_mat = StandardMaterial3D.new()
		_shadow_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_shadow_mat.blend_mode = BaseMaterial3D.BLEND_MODE_MUL
		_shadow_mat.albedo_texture = tex
	return _shadow_mat


## 零件掛在面板上時才有影子（在桌上、在箱子裡時不用）。
func set_shadow(node: Node3D, on: bool) -> void:
	var shadow := node.get_node_or_null("Shadow") as Node3D
	if shadow != null:
		shadow.visible = on


## 替零件加上黑色外框：每個網格再放一份自己，沿法線往外推一點、全黑、只畫背面，
## 從正面看就是一圈黑邊。它是網格的子節點，零件轉動、擺動時會跟著動。
func _add_outline(body: Node) -> void:
	if _outline_mat == null:
		_outline_mat = ShaderMaterial.new()
		_outline_mat.shader = load("res://shaders/outline.gdshader")
		_outline_mat.set_shader_parameter("width", OUTLINE_W)
		_outline_pick_mat = _outline_mat.duplicate() as ShaderMaterial
		_outline_pick_mat.set_shader_parameter("color", Color(1.0, 0.6, 0.15))
		_outline_pick_mat.set_shader_parameter("width", OUTLINE_W * 2.0)
	for mesh in meshes(body):
		var shell := MeshInstance3D.new()
		shell.mesh = mesh.mesh
		shell.material_override = _outline_mat
		shell.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		shell.set_meta("extra", true)
		shell.set_meta("shell", true)
		mesh.add_child(shell)


## 素材還沒做好的零件先用方塊代替。
func _placeholder_part(model: String) -> Node3D:
	var root := Node3D.new()
	var mesh := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = Vector3(0.95, 0.25, 0.2) if model == "shaft" else Vector3(0.7, 0.7, 0.2)
	mesh.mesh = box
	mesh.position.z = 0.2
	var m := StandardMaterial3D.new()
	m.albedo_color = Color(0.55, 0.45, 0.3)
	box.material = m
	root.add_child(mesh)
	var label := Label3D.new()
	label.text = model.substr(0, 3).to_upper()
	label.font = world.font
	label.font_size = 44
	label.pixel_size = 0.008
	label.position.z = 0.35
	root.add_child(label)
	return root


## 選零件時被選中的零件：黑框換成琥珀色，而且粗一點。
func set_picked(node: Node3D, on: bool) -> void:
	if bool(node.get_meta("picked", false)) == on:
		return
	node.set_meta("picked", on)
	for shell in node.find_children("*", "MeshInstance3D", true, false):
		if shell.has_meta("shell"):
			(shell as MeshInstance3D).material_override = _outline_pick_mat if on else _outline_mat


## 零件發光的程度：0 不亮，0.25 接上動力（擺放時的預覽），1 以上是點火。
func set_glow(node: Node3D, level: float) -> void:
	if is_equal_approx(float(node.get_meta("glow")), level):
		return
	node.set_meta("glow", level)
	for m: StandardMaterial3D in node.get_meta("mats"):
		m.emission_energy_multiplier = level * GLOW_GAIN


## 底座齒輪的相位：相鄰兩格差半個齒才咬得起來。odd 是「這一格的列加欄是奇數」。
func set_phase(node: Node3D, odd: bool) -> void:
	var phase := _meta(node, "phase") as Node3D
	if phase == null:
		return
	if str(node.get_meta("phase_axis")) == "x":
		phase.rotation.x = PIN_PHASE if odd else 0.0
	else:
		phase.rotation.z = GEAR_PHASE if odd else 0.0


## 接上動力時讓零件轉起來。speed 是 0 就停下來、回到靜止的姿勢；負的是反方向。
## 所有零件的轉速大小要一樣，相鄰的齒才會一直咬合。
func set_running(node: Node3D, speed: float) -> void:
	var runner := _meta(node, "run_player") as AnimationPlayer
	if runner == null:
		return
	if is_zero_approx(speed):
		if _spinning.has(node):
			_spinning.erase(node)
		runner.seek(0.0, true)
	else:
		_spinning[node] = speed


## 得分的瞬間：播一次 trigger（轉動不受影響）。
func play_trigger(node: Node3D, _run_speed: float) -> void:
	var anim := _meta(node, "anim") as AnimationPlayer
	if anim == null or not anim.has_animation("trigger"):
		return
	anim.stop()
	anim.play("trigger")


## 被鏽蝕（故障）的零件染成鏽色。
func set_rusted(node: Node3D, rusted: bool) -> void:
	if bool(node.get_meta("rusted", false)) == rusted:
		return
	node.set_meta("rusted", rusted)
	for m: StandardMaterial3D in node.get_meta("mats"):
		m.albedo_color = Color(0.75, 0.3, 0.16) if rusted else Color(1.0, 1.0, 1.0)


## 把零件模型改成半透明的影子：不畫黑框、不打光、永遠畫在最上面。
func ghostify(node: Node3D) -> void:
	for shell in node.find_children("*", "MeshInstance3D", true, false):
		if shell.has_meta("shell"):
			shell.visible = false
	for m: StandardMaterial3D in node.get_meta("mats"):
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		m.no_depth_test = true
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
