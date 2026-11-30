extends Node3D
## 3D 的機房：場景、燈光、鏡頭、零件的模型、蒸汽與火花的播放。
## 這裡只管「怎麼擺、怎麼亮、怎麼動」，規則都在 board.gd 和 run_state.gd。
## 素材的約定寫在 docs/asset_contract.md，素材由 art/lookdev/export_game.py 匯出。
##
## 畫面分兩層：
##   背景層（第 1 層）：機房。光影在 Blender 算好、分三個光層烤進貼圖，這裡不打光，只調每一層的強度。
##                     用 640×360 算，再加上霧氣和顆粒（shaders/bg_post.gdshader）。
##   前景層（第 2 層）：零件、木箱、箭頭、游標、跳出來的分數。即時打光，用 1280×720 算，所以零件最清楚。
## 兩層用同一個鏡頭位置（main.gd 把前景的鏡頭交給 front_camera）。

const Parts = preload("res://scripts/parts.gd")
const Board = preload("res://scripts/board.gd")

const AMBER := Color(1.0, 0.56, 0.12)
const GLOW := Color(1.0, 0.42, 0.06)                  # 零件接上動力時發出的光
const GLOW_GAIN := 2.6                                # 發光是乘在零件自己的顏色上，要放大才夠亮
const PART_Z := 0.10                                  # 零件貼在格子底面的高度
const DESK_Y := -3.75
const HAND_Y := DESK_Y + 0.585                        # 桌上零件的中心高度
const HAND_Z := 1.3                                   # 桌上零件離牆多遠
const HAND_SPACING := 1.4
const HAND_TILT := deg_to_rad(-24.0)                  # 桌上的零件立起來、正面對著鏡頭，看起來才會和掛在牆上時一樣
const PART_WIDTH := 1.16                              # 一個零件多寬（齒頂直徑加外框），排得比這個近就會疊在一起
const CRATE_SPACING := 2.2
const CRATE_ROWS_Z := [4.85, 7.3]                     # 選零件的兩排木箱離牆多遠
const OFFER_TILT := deg_to_rad(-40.0)                 # 箱子裡的零件朝著選零件時的鏡頭立起來
const OUTLINE_W := 0.03                               # 零件黑框的粗細
const FRONT := 2                                      # 前景層（VisualInstance3D.layers 的值）
const BACK := 1
const WARM := 4                                       # 暖機層：只有暖機用的小畫面看得到（見 warm_up）
const GEAR_PHASE := deg_to_rad(15.0)                  # 相鄰兩格的齒輪差半個齒，才咬得起來
const PIN_PHASE := deg_to_rad(45.0)                   # 傳動軸的針輪：相鄰格的齒正對過來時，針要轉 45 度夾住它
const FRAME_EDGE := 2.69                              # 面板外框的中線（右、上、下）
const FRAME_EDGE_LEFT := -3.69                        # 左邊多一道滑槽，外框在更左邊
const BOILER_FIRE := Vector3(-5.34, -2.3, 2.29)       # 爐門的位置
const CLOCK_CENTER := Vector3(7.72, 1.0, 1.2)
const BAKE_GROUPS := ["shell", "panel", "machines", "desk"]

const CAM_FOV := 40.0
## 鏡頭位置。要和 art/lookdev/export_game.py 的 POSES 一樣（霧氣圖是照這幾個位置算的）。
const POSES := {
	"game": [Vector3(0.0, 0.9, 13.05), Vector3(0.0, -0.67, 0.0)],
	"pick": [Vector3(0.0, 0.9, 12.4), Vector3(0.0, -4.0, 6.3)],
	"title": [Vector3(2.6, 0.6, 7.6), Vector3(6.6, 0.9, 1.6)],
}

var camera: Camera3D
var front_camera: Camera3D        # 前景層的鏡頭（在另一個畫面裡，main.gd 給的）；每一格都跟著 camera
var bg_material: ShaderMaterial   # 背景後製（霧氣、顆粒）的材質，main.gd 給的
var room: Node3D
var font: Font
var atmosphere: Node3D = null     # 舊的空間感節點；新場景改用烤好的霧氣圖，這裡保留欄位給舊程式判斷
var boiler_out: Node3D
var boiler_pos := BOILER_FIRE
var clock_center := CLOCK_CENTER

var _cam_pos := Vector3.ZERO
var _cam_look := Vector3.ZERO
var _pose := "title"
var _title := 1.0                 # 主畫面：鏡頭對著鐘面，月光調亮，鐘面才看得清楚
var _haze_weight := 1.0           # 鏡頭移動中霧氣圖先淡出，到位後換成新位置的再淡入
var _room_mats: Array[ShaderMaterial] = []
var _haze_tex := {}
var _key: SpotLight3D             # 照零件的主燈（位置和定裝畫面的主燈一樣）
var _desk_light: SpotLight3D
var _pick_light: SpotLight3D      # 選零件時才亮：照前排的木箱
var _fire_light: OmniLight3D
var _dawn_light: OmniLight3D
var _env: Environment
var _lamp_level := 1.0
var _fire_level := 0.15
var _dawn := 0.0
var _arrows: Array[Node3D] = []
var _fx_tex := {}
var _crates: Array[Node3D] = []
var _outline_mat: ShaderMaterial
var _outline_pick_mat: ShaderMaterial
var _shadow_mat: StandardMaterial3D
var _cell_lamps: Array[MeshInstance3D] = []
var _lamp_on: StandardMaterial3D
var _lamp_off: StandardMaterial3D
var _jam_marker: Node3D
var _cursor: Node3D
var _focus: Node3D                # 游標指著的東西：白色的四個角框
var _ghost: Node3D                # 拿著零件時，游標那一格上的半透明影子
var _ghost_id := ""
var _hands := {}
var _spinning := {}               # 正在轉的零件 → 轉速（正負是方向）
var _spin_time := 0.0             # 所有齒輪共用的時間，這樣轉起來才會一直咬合
var _boiler_row := 2
var _warm_keep: Array[Node3D] = []   # 暖機畫過的東西（藏起來留著）：材質留著，shader 才不會被釋放、下次又要重新編譯


func _ready() -> void:
	font = load("res://assets/fonts/cubic_11.ttf")
	_build_environment()
	_build_room()
	_build_lights()
	camera = Camera3D.new()
	camera.fov = CAM_FOV
	camera.near = 0.3
	camera.far = 80.0
	camera.cull_mask = BACK
	add_child(camera)
	camera.make_current()
	set_pose("title")
	_apply_look()


func _process(delta: float) -> void:
	if front_camera != null:
		front_camera.global_transform = camera.global_transform
		front_camera.fov = camera.fov
		front_camera.h_offset = camera.h_offset
		front_camera.v_offset = camera.v_offset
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


# ---------------------------------------------------------------- 場景與燈光

func _build_environment() -> void:
	_env = Environment.new()
	_env.background_mode = Environment.BG_COLOR
	_env.background_color = Color(0.0, 0.0, 0.0)
	_env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	_env.ambient_light_color = Color(0.2, 0.2, 0.25)
	_env.ambient_light_energy = 0.55
	var world_env := WorldEnvironment.new()
	world_env.environment = _env
	add_child(world_env)


func _build_room() -> void:
	var path := "res://assets/room/room.glb"
	if ResourceLoader.exists(path):
		room = (load(path) as PackedScene).instantiate()
	else:
		room = Node3D.new()
	add_child(room)
	var shader: Shader = load("res://shaders/room_bake.gdshader")
	var by_group := {}
	var dark := StandardMaterial3D.new()
	dark.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	dark.albedo_color = Color(0.02, 0.02, 0.03)
	for mesh in _meshes(room):
		mesh.layers = BACK
		mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		for s in mesh.mesh.get_surface_count():
			var source := mesh.mesh.surface_get_material(s)
			var group := (source.resource_name if source != null else "").trim_prefix("Bake_")
			if not BAKE_GROUPS.has(group):
				mesh.set_surface_override_material(s, dark)     # 時鐘的指針
				continue
			if not by_group.has(group):
				var m := ShaderMaterial.new()
				m.shader = shader
				for layer in ["base", "fire", "moon"]:
					var tex_path := "res://assets/room/bake/%s_%s.png" % [group, layer]
					if ResourceLoader.exists(tex_path):
						m.set_shader_parameter(layer + "_tex", load(tex_path))
				by_group[group] = m
				_room_mats.append(m)
			mesh.set_surface_override_material(s, by_group[group])
	for hand in ["HandHour", "HandMinute"]:
		_hands[hand] = room.find_child(hand, true, false)
	# 選零件用的兩排木箱。
	var crate_path := "res://assets/parts/crate.glb"
	if ResourceLoader.exists(crate_path):
		for row in 2:
			var crate := (load(crate_path) as PackedScene).instantiate() as Node3D
			crate.position = Vector3(0.0, DESK_Y, float(CRATE_ROWS_Z[row]))
			crate.visible = false
			add_child(crate)
			_own_materials(crate)
			_front(crate)
			_crates.append(crate)
	# 鍋爐的出力齒輪：在面板左邊的滑槽裡，和第一欄的零件咬合。
	boiler_out = _make_model("gear")
	for m: StandardMaterial3D in boiler_out.get_meta("mats"):
		m.albedo_color = Color(0.62, 0.6, 0.62)       # 暗一點，和玩家放的齒輪分開
	add_child(boiler_out)
	set_boiler_row(2)
	# 齒輪卡死（故障）時蓋在正中間那格上的鐵條。
	_jam_marker = Node3D.new()
	var iron := StandardMaterial3D.new()
	iron.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED   # 不打光：和箭頭、燈號同一種 shader，暖機少編譯一種
	iron.albedo_color = Color(0.13, 0.12, 0.1)
	for angle in [45.0, -45.0]:
		var bar := MeshInstance3D.new()
		var box := BoxMesh.new()
		box.size = Vector3(1.25, 0.16, 0.16)
		bar.mesh = box
		bar.rotation_degrees.z = angle
		bar.set_surface_override_material(0, iron)
		_jam_marker.add_child(bar)
	_jam_marker.position = Vector3(0.0, 0.0, 0.5)
	_jam_marker.visible = false
	add_child(_jam_marker)
	_front(_jam_marker)


func _build_lights() -> void:
	# 這些燈只照前景層（零件、木箱）。機房的光影是烤好的，不受它們影響。
	_key = SpotLight3D.new()
	_key.position = Vector3(0.0, 4.9, 8.2)
	_key.light_color = Color(1.0, 0.86, 0.66)
	_key.light_energy = 9.0
	_key.spot_range = 24.0
	_key.spot_angle = 36.0
	_key.spot_attenuation = 0.4
	# 不開即時陰影：零件的凹處髒污已經烤在貼圖裡，面板上的影子另外用一片深色補；手機也比較跑得動。
	_key.shadow_enabled = false
	add_child(_key)
	_key.look_at(Vector3(-0.3, -0.5, 0.2))
	_desk_light = SpotLight3D.new()
	_desk_light.position = Vector3(0.0, 1.0, 7.5)
	_desk_light.light_color = Color(1.0, 0.93, 0.78)
	_desk_light.light_energy = 0.0
	_desk_light.spot_range = 14.0
	_desk_light.spot_angle = 38.0
	add_child(_desk_light)
	_desk_light.look_at(Vector3(0.0, DESK_Y, 5.0))
	_pick_light = SpotLight3D.new()
	_pick_light.position = Vector3(0.0, 1.6, 11.0)
	_pick_light.light_color = Color(1.0, 0.93, 0.78)
	_pick_light.light_energy = 0.0
	_pick_light.spot_range = 14.0
	_pick_light.spot_angle = 44.0
	add_child(_pick_light)
	_pick_light.look_at(Vector3(0.0, DESK_Y, 6.6))
	_fire_light = OmniLight3D.new()
	_fire_light.light_color = Color(1.0, 0.4, 0.08)
	_fire_light.omni_range = 9.0
	_fire_light.light_energy = 0.4
	_fire_light.position = BOILER_FIRE + Vector3(0.9, 0.4, 1.6)
	add_child(_fire_light)
	# 天亮：從鐘面那一側照進來的金色光，平常是關的。
	_dawn_light = OmniLight3D.new()
	_dawn_light.light_color = Color(1.0, 0.72, 0.35)
	_dawn_light.omni_range = 40.0
	_dawn_light.omni_attenuation = 0.6
	_dawn_light.light_energy = 0.0
	_dawn_light.position = CLOCK_CENTER + Vector3(-3.0, 1.0, 6.0)
	add_child(_dawn_light)
	for light: Light3D in [_key, _desk_light, _pick_light, _fire_light, _dawn_light]:
		light.light_cull_mask = FRONT | WARM
		# 燈自己也要放在前景層：鏡頭只畫前景層時，不在那一層的燈會被當成看不到而不照。
		light.layers = FRONT
	play_fx("steam_idle", Vector3(-4.3, 3.6, 0.9), 2.4, 1.6, true)


## 讀節點上記的資料，沒有就回傳 null。（Godot 的 get_meta 在沒有資料時會報錯，就算給了預設值 null 也一樣。）
func _meta(node: Object, key: String) -> Variant:
	return node.get_meta(key) if node.has_meta(key) else null


## 環境設定（環境光）。前景的鏡頭也要用同一份。
func environment() -> Environment:
	return _env


## 把節點（和底下所有東西）放到前景層。
func _front(node: Node) -> void:
	if node is VisualInstance3D and not node.has_meta("back"):
		(node as VisualInstance3D).layers = FRONT
	for child in node.get_children():
		_front(child)


## 頂燈：平常是 1，停電（故障）時調到很暗。
func set_lamp(level: float) -> void:
	_lamp_level = level
	_apply_look()


## 鍋爐的火：0 只剩餘燼，1 燒到最旺。
func set_fire(level: float) -> void:
	_fire_level = level
	_apply_look()


## 天亮的程度：0 是夜裡，1 是整個機房變成金色。
func set_dawn(t: float) -> void:
	_dawn = t
	_apply_look()


## 把頂燈、爐火、天亮的程度套到所有地方：烤好的機房貼圖、霧氣、照零件的燈。
func _apply_look() -> void:
	var moon := (Vector3(1.0, 1.0, 1.0) * lerpf(1.0, 3.2, _title)).lerp(Vector3(3.4, 2.0, 0.75), _dawn)
	for m in _room_mats:
		m.set_shader_parameter("lamp", lerpf(_lamp_level, 1.0, _dawn * 0.5))
		m.set_shader_parameter("fire", 0.38 + 0.45 * _fire_level)
		m.set_shader_parameter("moon", moon)
	if bg_material != null:
		bg_material.set_shader_parameter("haze", _haze_weight * lerpf(_lamp_level, 1.6, _dawn))
		bg_material.set_shader_parameter("hazefire", _haze_weight * (0.8 + 0.3 * _fire_level))
	if _key != null:
		_key.light_energy = 9.0 * _lamp_level
		_fire_light.light_energy = 0.3 + 3.0 * _fire_level
		_dawn_light.light_energy = 10.0 * _dawn
		_env.ambient_light_color = Color(0.2, 0.2, 0.25).lerp(Color(0.6, 0.45, 0.25), _dawn)
		_env.ambient_light_energy = lerpf(0.55, 1.0, _dawn)


## 換成某個鏡頭位置的霧氣圖。
func _use_haze(pose: String) -> void:
	if bg_material == null:
		return
	for kind in ["haze", "hazefire"]:
		var key := "%s_%s" % [kind, pose]
		if not _haze_tex.has(key):
			var path := "res://assets/room/%s.png" % key
			_haze_tex[key] = load(path) if ResourceLoader.exists(path) else null
		bg_material.set_shader_parameter(kind + "_tex", _haze_tex[key])


# ---------------------------------------------------------------- 零件

func _meshes(node: Node) -> Array[MeshInstance3D]:
	var list: Array[MeshInstance3D] = []
	if node.has_meta("extra"):
		return list
	if node is MeshInstance3D:
		list.append(node)
	for child in node.get_children():
		list.append_array(_meshes(child))
	return list


## 每個零件有自己的一份材質（發光、鏽蝕都是一個一個調的）。顏色貼圖是模型裡帶的。回傳這些材質。
func _own_materials(node: Node) -> Array:
	var copies := []
	for mesh in _meshes(node):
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
func _make_model(model: String) -> Node3D:
	var holder := Node3D.new()
	var path := "res://assets/parts/%s.glb" % model
	var body: Node3D
	if ResourceLoader.exists(path):
		body = (load(path) as PackedScene).instantiate()
	else:
		body = _placeholder_part(model)
	body.name = "Model"
	holder.add_child(body)
	holder.set_meta("mats", _own_materials(body))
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
	_front(holder)
	return holder


## 做出一個零件。回傳的節點帶著這些資料：part、mats（自己的材質）、anim（動畫播放器）。
func make_part(part: Dictionary) -> Node3D:
	var holder := _make_model(Parts.DEFS[part.id].model)
	if part.id == "shaft_v":
		holder.get_node("Model").rotation.z = PI / 2.0
	holder.set_meta("part", part)
	# 落在面板上的影子（面板的光影是烤好的，零件的影子要另外補）。它在背景層，所以不會蓋到別的零件。
	var shadow := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2(1.7, 1.7)
	shadow.mesh = quad
	shadow.material_override = _shadow_material()
	shadow.position = Vector3(0.0, -0.09, 0.006)
	shadow.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	shadow.set_meta("extra", true)
	shadow.set_meta("back", true)
	shadow.layers = BACK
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
			_own_materials(badge)
			badge.set_meta("extra", true)
			_front(badge)
	return holder


func _shadow_material() -> StandardMaterial3D:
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
	for mesh in _meshes(body):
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
	label.font = font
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


func cell_pos(i: int) -> Vector3:
	@warning_ignore("integer_division")
	return Vector3(float(i % Board.N) - 2.0, 2.0 - float(i / Board.N), PART_Z)


## 這一格的列加欄是不是奇數（決定齒輪的相位和轉的方向）。
func cell_odd(i: int) -> bool:
	@warning_ignore("integer_division")
	return (i % Board.N + i / Board.N) % 2 == 1


## 齒輪要和隔壁咬合：相鄰的格子差半個齒。
func cell_spin(i: int) -> float:
	return GEAR_PHASE if cell_odd(i) else 0.0


## 相鄰的齒輪轉的方向相反。
func cell_direction(i: int) -> float:
	return -1.0 if cell_odd(i) else 1.0


## 桌上零件排列的間距。零件少的時候置中；多的時候往左邊多用一點空間（右下角是按鈕）。
func _hand_spacing(count: int) -> float:
	var room_width := 8.6 if count <= 7 else 10.6
	return minf(HAND_SPACING, room_width / maxf(1.0, float(count - 1)))


## 桌上第 k 個零件（總共 count 個）的位置。
func hand_pos(k: int, count: int) -> Vector3:
	var center := 0.0 if count <= 7 else -0.9
	var x := center + (float(k) - float(count - 1) * 0.5) * _hand_spacing(count)
	return Vector3(x, HAND_Y, HAND_Z)


## 桌上的零件要和牆上的在畫面上一樣大：離鏡頭比較近，所以縮小一點。
## 桌上零件太多、排得比零件還窄時，再縮小到不會互相疊到。
func hand_scale(count := 1) -> float:
	var cam: Vector3 = POSES.game[0]
	var same_size := cam.distance_to(Vector3(0.0, HAND_Y, HAND_Z)) / cam.distance_to(Vector3(0.0, 0.0, PART_Z))
	return same_size * minf(1.0, _hand_spacing(count) / PART_WIDTH)


## 箱子裡第 k 個零件的位置：兩排、每排三個。
func crate_slot(k: int) -> Vector3:
	@warning_ignore("integer_division")
	var row := k / 3
	return Vector3((float(k % 3) - 1.0) * CRATE_SPACING, DESK_Y + 0.68, float(CRATE_ROWS_Z[row]))


func show_crate(on: bool) -> void:
	for crate in _crates:
		crate.visible = on


# ---------------------------------------------------------------- 鏡頭

func set_pose(pose: String) -> void:
	_pose = pose
	_cam_pos = POSES[pose][0]
	_cam_look = POSES[pose][1]
	_haze_weight = 1.0
	_title = 1.0 if pose == "title" else 0.0
	_use_haze(pose)
	_desk_light.light_energy = 6.0 if pose == "game" else (9.0 if pose == "pick" else 0.0)
	_pick_light.light_energy = 12.0 if pose == "pick" else 0.0
	_apply_camera()
	_apply_look()


func _apply_camera() -> void:
	camera.position = _cam_pos
	camera.look_at(_cam_look)


## 鏡頭移到另一個位置。回傳 Tween，可以 await 它的 finished。
## 選零件時鏡頭往下看桌面，桌燈跟著調亮，木箱裡的零件才看得清楚。
## 霧氣圖是照固定的鏡頭位置算的，所以移動時先淡出，到位後換成新位置的再淡入。
func move_camera(pose: String, seconds: float) -> Tween:
	var light := create_tween()
	light.tween_property(_desk_light, "light_energy", 6.0 if pose == "game" else (9.0 if pose == "pick" else 0.0), maxf(seconds, 0.01))
	light.parallel().tween_property(_pick_light, "light_energy", 12.0 if pose == "pick" else 0.0, maxf(seconds, 0.01))
	var from_pos := _cam_pos
	var from_look := _cam_look
	var to_pos: Vector3 = POSES[pose][0]
	var to_look: Vector3 = POSES[pose][1]
	var from_pose := _pose
	_pose = pose
	var tween := create_tween()
	tween.set_trans(Tween.TRANS_SINE).set_ease(Tween.EASE_IN_OUT)
	tween.tween_method(func(t: float) -> void:
		_cam_pos = from_pos.lerp(to_pos, t)
		_cam_look = from_look.lerp(to_look, t)
		_apply_camera()
		_use_haze(from_pose if t < 0.5 else pose)
		_title = lerpf(1.0 if from_pose == "title" else 0.0, 1.0 if pose == "title" else 0.0, t)
		_haze_weight = clampf(1.0 - t / 0.3, 0.0, 1.0) if t < 0.5 else clampf((t - 0.7) / 0.3, 0.0, 1.0)
		_apply_look(), 0.0, 1.0, maxf(seconds, 0.01))
	return tween


# ---------------------------------------------------------------- 推動預告、故障標記

## 在盤邊放箭頭，表示下一回合哪幾排要往哪邊推。lines 是 [{axis, index, dir}]。
func set_arrows(lines: Array) -> void:
	for arrow in _arrows:
		arrow.queue_free()
	_arrows.clear()
	for line in lines:
		var arrow := MeshInstance3D.new()
		var prism := PrismMesh.new()
		prism.size = Vector3(0.3, 0.3, 0.08)
		arrow.mesh = prism
		var m := StandardMaterial3D.new()
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		m.albedo_color = AMBER
		arrow.set_surface_override_material(0, m)
		arrow.layers = FRONT
		var offset := 2.0 - float(int(line.index))
		var toward := int(line.dir)
		if line.axis == "row":
			# 放在外框上（齒輪的齒伸不到的地方）。往左滑的箭頭在滑槽左邊的外框上。
			arrow.position = Vector3(FRAME_EDGE if toward > 0 else FRAME_EDGE_LEFT, offset, 0.3)
			arrow.rotation.z = -PI / 2.0 if toward > 0 else PI / 2.0
		else:
			arrow.position = Vector3(-offset, -FRAME_EDGE * float(toward), 0.3)
			arrow.rotation.z = PI if toward > 0 else 0.0
		add_child(arrow)
		_arrows.append(arrow)


## 每一格左上角有一顆小燈。亮著表示：點火時（盤面滑動之後）那一格的零件會接到動力。
## 燈放在格線交叉的角落，那裡是齒輪的齒掃不到的地方。
func set_cell_lamps(lit_cells: Dictionary) -> void:
	if _cell_lamps.is_empty():
		_lamp_on = StandardMaterial3D.new()
		_lamp_on.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_lamp_on.albedo_color = AMBER
		_lamp_off = StandardMaterial3D.new()
		_lamp_off.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_lamp_off.albedo_color = Color(0.07, 0.055, 0.04)
		for i in Board.N * Board.N:
			var lamp := MeshInstance3D.new()
			var box := BoxMesh.new()
			box.size = Vector3(0.12, 0.12, 0.06)
			lamp.mesh = box
			lamp.position = cell_pos(i) + Vector3(-0.44, 0.44, 0.04)
			lamp.layers = FRONT
			add_child(lamp)
			_cell_lamps.append(lamp)
	for i in _cell_lamps.size():
		_cell_lamps[i].set_surface_override_material(0, _lamp_on if lit_cells.has(i) else _lamp_off)


## 游標指到的格子：一個琥珀色的框。cell 給 -1 就藏起來。
func set_cursor(cell: int) -> void:
	if _cursor == null:
		_cursor = Node3D.new()
		var m := StandardMaterial3D.new()
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		m.albedo_color = AMBER
		for side in 4:
			var bar := MeshInstance3D.new()
			var box := BoxMesh.new()
			box.size = Vector3(0.98, 0.05, 0.05) if side < 2 else Vector3(0.05, 0.98, 0.05)
			bar.mesh = box
			bar.position = [Vector3(0, 0.47, 0), Vector3(0, -0.47, 0), Vector3(0.47, 0, 0), Vector3(-0.47, 0, 0)][side]
			bar.set_surface_override_material(0, m)
			bar.layers = FRONT
			_cursor.add_child(bar)
		add_child(_cursor)
	_cursor.visible = cell >= 0
	if cell >= 0:
		_cursor.position = cell_pos(cell) + Vector3(0.0, 0.0, 0.45)


## 游標指著的東西：白色的四個角框。size 是框的邊長，tilt 是繞 X 軸傾斜（桌上和箱子裡的零件是立起來的）。
func set_focus(at: Vector3, size: float, tilt := 0.0) -> void:
	if _focus == null:
		_focus = Node3D.new()
		var m := StandardMaterial3D.new()
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		m.albedo_color = Color(0.96, 0.96, 0.92)
		m.no_depth_test = true               # 永遠畫在最上面，不會被零件擋住
		m.render_priority = 10
		for corner in 4:
			var sx := 1.0 if corner % 2 == 0 else -1.0
			var sy := 1.0 if corner < 2 else -1.0
			for horizontal in [true, false]:
				var bar := MeshInstance3D.new()
				var box := BoxMesh.new()
				box.size = Vector3(0.24, 0.055, 0.03) if horizontal else Vector3(0.055, 0.24, 0.03)
				bar.mesh = box
				bar.position = Vector3(sx * 0.38, sy * 0.5, 0.0) if horizontal else Vector3(sx * 0.5, sy * 0.38, 0.0)
				bar.set_surface_override_material(0, m)
				bar.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
				bar.layers = FRONT
				_focus.add_child(bar)
		add_child(_focus)
	_focus.visible = true
	_focus.position = at
	_focus.rotation = Vector3(tilt, 0.0, 0.0)
	_focus.scale = Vector3.ONE * size


func hide_focus() -> void:
	if _focus != null:
		_focus.visible = false


## 拿著零件時，游標那一格上的半透明影子：放下之前就看得到結果。不能放的格子影子是紅的。
func show_ghost(part: Dictionary, cell: int, ok: bool) -> void:
	var key := str(part.id)
	if _ghost == null or _ghost_id != key:
		if _ghost != null:
			_ghost.queue_free()
		_ghost = _make_model(Parts.DEFS[part.id].model)
		if part.id == "shaft_v":
			_ghost.get_node("Model").rotation.z = PI / 2.0
		_ghostify(_ghost)
		add_child(_ghost)
		_ghost_id = key
	for m: StandardMaterial3D in _ghost.get_meta("mats"):
		m.albedo_color = Color(1.35, 1.3, 1.2, 0.62) if ok else Color(1.0, 0.3, 0.25, 0.6)
	_ghost.position = cell_pos(cell) + Vector3(0.0, 0.0, 0.02)
	set_phase(_ghost, cell_odd(cell))
	_ghost.visible = true


## 把零件模型改成半透明的影子：不畫黑框、不打光、永遠畫在最上面。
func _ghostify(node: Node3D) -> void:
	for shell in node.find_children("*", "MeshInstance3D", true, false):
		if shell.has_meta("shell"):
			shell.visible = false
	for m: StandardMaterial3D in node.get_meta("mats"):
		m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		m.no_depth_test = true
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED


func hide_ghost() -> void:
	if _ghost != null:
		_ghost.visible = false


## 每個預告箭頭在場景裡的位置。
func arrow_positions() -> Array[Vector3]:
	var list: Array[Vector3] = []
	for arrow in _arrows:
		list.append(arrow.position)
	return list


## 箭頭閃一下（滑動發生的那一刻）。
func flash_arrows() -> void:
	for arrow in _arrows:
		var tween := arrow.create_tween()
		tween.tween_property(arrow, "scale", Vector3.ONE * 1.9, 0.08)
		tween.tween_property(arrow, "scale", Vector3.ONE, 0.25)


## 鏡頭震一下（整排零件滑動、撞到定位時）。
func shake(amount: float, seconds: float) -> void:
	var tween := create_tween()
	tween.tween_method(func(t: float) -> void:
		var fade := 1.0 - t
		camera.h_offset = sin(t * 55.0) * amount * fade
		camera.v_offset = cos(t * 47.0) * amount * 0.6 * fade, 0.0, 1.0, maxf(seconds, 0.01))
	tween.tween_callback(func() -> void:
		camera.h_offset = 0.0
		camera.v_offset = 0.0)


func set_jam(on: bool) -> void:
	_jam_marker.visible = on


## 鍋爐的出力齒輪換到哪一排。它在第 −1 欄，所以相位和第 0 欄的零件剛好差半個齒。
func set_boiler_row(row: int) -> void:
	_boiler_row = row
	if boiler_out != null:
		boiler_out.position = Vector3(-3.0, 2.0 - float(row), PART_Z)
		set_phase(boiler_out, (row + 1) % 2 == 1)


func set_boiler_running(on: bool) -> void:
	if boiler_out != null:
		set_running(boiler_out, (1.5 * (-1.0 if (_boiler_row + 1) % 2 == 1 else 1.0)) if on else 0.0)


## 鐘塔的機構：舊場景每過一個小時會裝上一段。新場景還沒有這一組，先留著空的函式。
func show_segment(_n: int) -> void:
	pass


func hide_segments() -> void:
	pass


# ---------------------------------------------------------------- 蒸汽、火花、跳出來的分數

## 播放一張 4×4 的序列圖（Blender 算好的），播完自己消失。loop 為 true 時一直循環。
func play_fx(file: String, at: Vector3, size: float, seconds: float, loop := false) -> Sprite3D:
	var sprite := _fx_sprite(file, size)
	if sprite == null:
		return null
	sprite.position = at
	add_child(sprite)
	var tween := sprite.create_tween()
	if loop:
		tween.set_loops()
	tween.tween_method(func(f: float) -> void: sprite.frame = mini(int(f), 15), 0.0, 16.0, seconds)
	if not loop:
		tween.tween_callback(sprite.queue_free)
	return sprite


## 一張 4×4 序列圖的 Sprite3D（還沒加進場景）。沒有這張圖就回傳 null。
func _fx_sprite(file: String, size: float) -> Sprite3D:
	if not _fx_tex.has(file):
		var path := "res://assets/fx/%s.png" % file
		_fx_tex[file] = load(path) if ResourceLoader.exists(path) else null
	var tex: Texture2D = _fx_tex[file]
	if tex == null:
		return null
	var sprite := Sprite3D.new()
	sprite.texture = tex
	sprite.hframes = 4
	sprite.vframes = 4
	sprite.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	sprite.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
	sprite.shaded = false
	sprite.pixel_size = size / (float(tex.get_width()) / 4.0)
	sprite.layers = FRONT
	return sprite


## 從零件上跳出來的分數。
func popup(at: Vector3, text: String, color: Color) -> void:
	var label := _popup_label(text, color)
	label.position = at + Vector3(0.25, 0.3, 0.6)
	add_child(label)
	var tween := label.create_tween()
	tween.tween_property(label, "position:y", label.position.y + 0.7, 0.7)
	tween.parallel().tween_property(label, "modulate:a", 0.0, 0.7).set_ease(Tween.EASE_IN).set_trans(Tween.TRANS_QUAD)
	tween.tween_callback(label.queue_free)


func _popup_label(text: String, color: Color) -> Label3D:
	var label := Label3D.new()
	label.text = text
	label.font = font
	label.font_size = 44
	label.pixel_size = 0.016
	label.outline_size = 12
	label.outline_modulate = Color(0.0, 0.0, 0.0)
	label.modulate = color
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.no_depth_test = true
	label.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
	label.layers = FRONT
	return label


## 時鐘的指針。玩家在鐘塔裡面，看到的是鐘面的背面。
func set_clock(hours: float) -> void:
	var hour_hand := _hands.get("HandHour") as Node3D
	var minute_hand := _hands.get("HandMinute") as Node3D
	if hour_hand == null or minute_hand == null:
		return
	hour_hand.rotation.z = TAU * fmod(hours, 12.0) / 12.0
	minute_hand.rotation.z = TAU * fmod(hours, 1.0)


# ---------------------------------------------------------------- 暖機

## 瀏覽器第一次畫某一種材質時要先讀檔、編譯 shader，那一幀會卡住（開局、第一次點火、第一次開箱子最明顯）。
## 主畫面出現之後，在一個看不見的小畫面裡，把遊戲中會用到的模型、材質、特效每一樣畫一次，一幀一樣，
## 這些事就在玩家看主畫面時做完。畫過的東西藏起來留著：材質還在，shader 才不會被釋放、之後又要重新編譯。
func warm_up() -> void:
	if DisplayServer.get_name() == "headless":
		return
	# 等主畫面真的畫出來、送到螢幕上之後才開始，不然主畫面會被拖慢
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var view := SubViewport.new()
	view.size = Vector2i(128, 72)
	view.world_3d = get_viewport().find_world_3d()
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(view)
	var cam := Camera3D.new()
	cam.fov = CAM_FOV
	cam.near = 0.3
	cam.far = 80.0
	cam.cull_mask = FRONT | WARM      # 燈放在前景層，鏡頭要看得到那一層，燈才會照到暖機的東西
	cam.environment = _env
	view.add_child(cam)
	cam.look_at_from_position(POSES.game[0], POSES.game[1])
	cam.current = true
	for step in _warm_steps():
		if not is_inside_tree():
			return
		var node: Node3D = step.call()
		if node == null:
			continue
		node.position = cell_pos(12)
		_set_layers(node, WARM)
		add_child(node)
		await get_tree().process_frame
		node.visible = false
		_warm_keep.append(node)
	view.queue_free()


## 暖機要畫的東西：每一種零件（平常和拿著時的影子）、變體牌子、木箱、特效、跳出來的分數、
## 面板上的影子、箭頭與燈號（不打光）、游標角框（永遠在最上面）。
func _warm_steps() -> Array[Callable]:
	var models := ["crate"]
	for id in Parts.DEFS:
		var model := str(Parts.DEFS[id].model)
		if not models.has(model):
			models.append(model)
	var steps: Array[Callable] = []
	# 各個鏡頭位置的霧氣圖先讀進來（第一次選零件時才讀會頓一下）
	steps.append(func() -> Node3D:
		for pose in POSES:
			for kind in ["haze", "hazefire"]:
				var key := "%s_%s" % [kind, pose]
				if not _haze_tex.has(key):
					var path := "res://assets/room/%s.png" % key
					_haze_tex[key] = load(path) if ResourceLoader.exists(path) else null
		return null)
	# 同一種 shader 的東西放在同一幀：所有零件、所有零件的影子、所有牌子、所有特效各一幀
	steps.append(func() -> Node3D: return _warm_group(models.map(func(model: String) -> Node3D: return _make_model(model))))
	steps.append(func() -> Node3D:
		return _warm_group(models.map(func(model: String) -> Node3D:
			var node := _make_model(model)
			_ghostify(node)
			return node)))
	steps.append(func() -> Node3D:
		var badges := []
		for variant in Parts.VARIANTS:
			var badge_path := "res://assets/parts/badge_%s.glb" % variant
			if ResourceLoader.exists(badge_path):
				var badge := (load(badge_path) as PackedScene).instantiate() as Node3D
				_own_materials(badge)
				badges.append(badge)
		return _warm_group(badges))
	steps.append(func() -> Node3D:
		return _warm_group(["steam_puff", "sparks", "steam_idle", "steam_leak"].map(func(file: String) -> Node3D: return _fx_sprite(file, 2.0))))
	steps.append(func() -> Node3D: return _popup_label("+8", AMBER))
	var unshaded := StandardMaterial3D.new()
	unshaded.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	var on_top := unshaded.duplicate() as StandardMaterial3D
	on_top.no_depth_test = true
	on_top.render_priority = 10
	for m: Material in [_shadow_material(), unshaded, on_top]:
		steps.append(func() -> Node3D:
			var mesh := MeshInstance3D.new()
			mesh.mesh = QuadMesh.new() if m == _shadow_mat else BoxMesh.new()
			mesh.material_override = m
			return mesh)
	return steps


## 把好幾個東西放進同一個節點（暖機一幀畫完）。
func _warm_group(nodes: Array) -> Node3D:
	var holder := Node3D.new()
	for node in nodes:
		if node != null:
			holder.add_child(node)
	return holder


func _set_layers(node: Node, layers: int) -> void:
	if node is VisualInstance3D:
		(node as VisualInstance3D).layers = layers
	for child in node.get_children():
		_set_layers(child, layers)
