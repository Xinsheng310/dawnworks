extends Node3D
## 3D 的機房：場景、燈光、鏡頭、各種位置的換算。零件模型、面板標記、特效、暖機分在四個檔案：
##   part_models.gd（world.parts）、board_marks.gd（world.marks）、world_fx.gd（world.fx）、warm_up.gd。
## 這裡只管「怎麼擺、怎麼亮、怎麼動」，規則都在 board.gd 和 run_state.gd。
## 素材的約定寫在 docs/asset_contract.md，素材由 art/lookdev/export_game.py 匯出。
##
## 畫面分兩層：
##   背景層（第 1 層）：機房。光影在 Blender 算好、分三個光層烤進貼圖，這裡不打光，只調每一層的強度。
##                     用 640×360 算，再加上霧氣和顆粒（shaders/bg_post.gdshader）。
##   前景層（第 2 層）：零件、木箱、箭頭、游標、跳出來的分數。即時打光，用 1280×720 算，所以零件最清楚。
## 兩層用同一個鏡頭位置（main.gd 把前景的鏡頭交給 front_camera）。

const Board = preload("res://scripts/board.gd")
const PartModels = preload("res://scripts/part_models.gd")
const BoardMarks = preload("res://scripts/board_marks.gd")
const WorldFx = preload("res://scripts/world_fx.gd")
const WarmUp = preload("res://scripts/warm_up.gd")

const AMBER := Color(1.0, 0.56, 0.12)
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
const FRONT := 2                                      # 前景層（VisualInstance3D.layers 的值）
const BACK := 1
const WARM := 4                                       # 暖機層：只有暖機用的小畫面看得到（見 warm_up）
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

var parts: PartModels             # 零件的模型、材質與動作
var marks: BoardMarks             # 面板上的箭頭、燈號、游標、影子
var fx: WorldFx                   # 蒸汽、火花、跳出來的分數
var camera: Camera3D
var front_camera: Camera3D        # 前景層的鏡頭（在另一個畫面裡，main.gd 給的）；每一格都跟著 camera
var bg_material: ShaderMaterial   # 背景後製（霧氣、顆粒）的材質，main.gd 給的
var room: Node3D
var font: Font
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
var _crates: Array[Node3D] = []
var _hands := {}
var _boiler_row := 2


func _ready() -> void:
	font = load("res://assets/fonts/cubic_11.ttf")
	parts = PartModels.new(self)
	marks = BoardMarks.new(self)
	fx = WorldFx.new(self)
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
	parts.update(delta)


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
	for mesh in parts.meshes(room):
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
			parts.own_materials(crate)
			to_front(crate)
			_crates.append(crate)
	marks.build()
	# 鍋爐的出力齒輪：在面板左邊的滑槽裡，和第一欄的零件咬合。
	boiler_out = parts.make_model("gear")
	for m: StandardMaterial3D in boiler_out.get_meta("mats"):
		m.albedo_color = Color(0.62, 0.6, 0.62)       # 暗一點，和玩家放的齒輪分開
	add_child(boiler_out)
	set_boiler_row(2)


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
	fx.play("steam_idle", Vector3(-4.3, 3.6, 0.9), 2.4, 1.6, true)


## 環境設定（環境光）。前景的鏡頭也要用同一份。
func environment() -> Environment:
	return _env


## 把節點（和底下所有東西）放到前景層。
func to_front(node: Node) -> void:
	if node is VisualInstance3D and not node.has_meta("back"):
		(node as VisualInstance3D).layers = FRONT
	for child in node.get_children():
		to_front(child)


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


## 先把每個鏡頭位置的霧氣圖都讀進來（暖機時用）。
func load_all_haze() -> void:
	for pose in POSES:
		for kind in ["haze", "hazefire"]:
			_haze_texture("%s_%s" % [kind, pose])


func _haze_texture(key: String) -> Texture2D:
	if not _haze_tex.has(key):
		var path := "res://assets/room/%s.png" % key
		_haze_tex[key] = load(path) if ResourceLoader.exists(path) else null
	return _haze_tex[key]


## 換成某個鏡頭位置的霧氣圖。
func _use_haze(pose: String) -> void:
	if bg_material == null:
		return
	for kind in ["haze", "hazefire"]:
		bg_material.set_shader_parameter(kind + "_tex", _haze_texture("%s_%s" % [kind, pose]))


# ---------------------------------------------------------------- 位置


func cell_pos(i: int) -> Vector3:
	@warning_ignore("integer_division")
	return Vector3(float(i % Board.N) - 2.0, 2.0 - float(i / Board.N), PART_Z)


## 這一格的列加欄是不是奇數（決定齒輪的相位和轉的方向）。
func cell_odd(i: int) -> bool:
	@warning_ignore("integer_division")
	return (i % Board.N + i / Board.N) % 2 == 1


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


# ---------------------------------------------------------------- 鏡頭震動、鍋爐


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


## 鍋爐的出力齒輪換到哪一排。它在第 −1 欄，所以相位和第 0 欄的零件剛好差半個齒。
func set_boiler_row(row: int) -> void:
	_boiler_row = row
	if boiler_out != null:
		boiler_out.position = Vector3(-3.0, 2.0 - float(row), PART_Z)
		parts.set_phase(boiler_out, (row + 1) % 2 == 1)


func set_boiler_running(on: bool) -> void:
	if boiler_out != null:
		parts.set_running(boiler_out, (1.5 * (-1.0 if (_boiler_row + 1) % 2 == 1 else 1.0)) if on else 0.0)


## 時鐘的指針。玩家在鐘塔裡面，看到的是鐘面的背面。
func set_clock(hours: float) -> void:
	var hour_hand := _hands.get("HandHour") as Node3D
	var minute_hand := _hands.get("HandMinute") as Node3D
	if hour_hand == null or minute_hand == null:
		return
	hour_hand.rotation.z = TAU * fmod(hours, 12.0) / 12.0
	minute_hand.rotation.z = TAU * fmod(hours, 1.0)


## 暖機（見 warm_up.gd）。主畫面出現後呼叫，做完才回來。
func warm_up() -> void:
	await WarmUp.new(self).run()
