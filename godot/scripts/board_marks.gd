extends RefCounted
## 面板上的標記：滑動預告的箭頭、每一格的通電燈號、游標框、游標指著的角框、拿著零件時的影子、卡死的鐵條。
## 由 world.gd 建立（world.marks）。

const World = preload("res://scripts/world.gd")
const Parts = preload("res://scripts/parts.gd")
const Board = preload("res://scripts/board.gd")

const FRAME_EDGE := 2.69                              # 面板外框的中線（右、上、下）
const FRAME_EDGE_LEFT := -3.69                        # 左邊多一道滑槽，外框在更左邊

var world: World
var _arrows: Array[Node3D] = []
var _cell_lamps: Array[MeshInstance3D] = []
var _lamp_on: StandardMaterial3D
var _lamp_off: StandardMaterial3D
var _jam_marker: Node3D
var _cursor: Node3D
var _focus: Node3D                # 游標指著的東西：白色的四個角框
var _ghost: Node3D                # 拿著零件時，游標那一格上的半透明影子
var _ghost_id := ""


func _init(owner_world: World) -> void:
	world = owner_world


## 做出卡死的鐵條（平常藏起來）。
func build() -> void:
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
	world.add_child(_jam_marker)
	world.to_front(_jam_marker)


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
		m.albedo_color = World.AMBER
		arrow.set_surface_override_material(0, m)
		arrow.layers = World.FRONT
		var offset := 2.0 - float(int(line.index))
		var toward := int(line.dir)
		if line.axis == "row":
			# 放在外框上（齒輪的齒伸不到的地方）。往左滑的箭頭在滑槽左邊的外框上。
			arrow.position = Vector3(FRAME_EDGE if toward > 0 else FRAME_EDGE_LEFT, offset, 0.3)
			arrow.rotation.z = -PI / 2.0 if toward > 0 else PI / 2.0
		else:
			arrow.position = Vector3(-offset, -FRAME_EDGE * float(toward), 0.3)
			arrow.rotation.z = PI if toward > 0 else 0.0
		world.add_child(arrow)
		_arrows.append(arrow)


## 每一格左上角有一顆小燈。亮著表示：點火時（盤面滑動之後）那一格的零件會接到動力。
## 燈放在格線交叉的角落，那裡是齒輪的齒掃不到的地方。
func set_cell_lamps(lit_cells: Dictionary) -> void:
	if _cell_lamps.is_empty():
		_lamp_on = StandardMaterial3D.new()
		_lamp_on.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_lamp_on.albedo_color = World.AMBER
		_lamp_off = StandardMaterial3D.new()
		_lamp_off.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		_lamp_off.albedo_color = Color(0.07, 0.055, 0.04)
		for i in Board.N * Board.N:
			var lamp := MeshInstance3D.new()
			var box := BoxMesh.new()
			box.size = Vector3(0.12, 0.12, 0.06)
			lamp.mesh = box
			lamp.position = world.cell_pos(i) + Vector3(-0.44, 0.44, 0.04)
			lamp.layers = World.FRONT
			world.add_child(lamp)
			_cell_lamps.append(lamp)
	for i in _cell_lamps.size():
		_cell_lamps[i].set_surface_override_material(0, _lamp_on if lit_cells.has(i) else _lamp_off)


## 游標指到的格子：一個琥珀色的框。cell 給 -1 就藏起來。
func set_cursor(cell: int) -> void:
	if _cursor == null:
		_cursor = Node3D.new()
		var m := StandardMaterial3D.new()
		m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		m.albedo_color = World.AMBER
		for side in 4:
			var bar := MeshInstance3D.new()
			var box := BoxMesh.new()
			box.size = Vector3(0.98, 0.05, 0.05) if side < 2 else Vector3(0.05, 0.98, 0.05)
			bar.mesh = box
			bar.position = [Vector3(0, 0.47, 0), Vector3(0, -0.47, 0), Vector3(0.47, 0, 0), Vector3(-0.47, 0, 0)][side]
			bar.set_surface_override_material(0, m)
			bar.layers = World.FRONT
			_cursor.add_child(bar)
		world.add_child(_cursor)
	_cursor.visible = cell >= 0
	if cell >= 0:
		_cursor.position = world.cell_pos(cell) + Vector3(0.0, 0.0, 0.45)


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
				bar.layers = World.FRONT
				_focus.add_child(bar)
		world.add_child(_focus)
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
		_ghost = world.parts.make_model(Parts.DEFS[part.id].model)
		if part.id == "shaft_v":
			_ghost.get_node("Model").rotation.z = PI / 2.0
		world.parts.ghostify(_ghost)
		world.add_child(_ghost)
		_ghost_id = key
	for m: StandardMaterial3D in _ghost.get_meta("mats"):
		m.albedo_color = Color(1.35, 1.3, 1.2, 0.62) if ok else Color(1.0, 0.3, 0.25, 0.6)
	_ghost.position = world.cell_pos(cell) + Vector3(0.0, 0.0, 0.02)
	world.parts.set_phase(_ghost, world.cell_odd(cell))
	_ghost.visible = true


func hide_ghost() -> void:
	if _ghost != null:
		_ghost.visible = false


## 箭頭閃一下（滑動發生的那一刻）。
func flash_arrows() -> void:
	for arrow in _arrows:
		var tween := arrow.create_tween()
		tween.tween_property(arrow, "scale", Vector3.ONE * 1.9, 0.08)
		tween.tween_property(arrow, "scale", Vector3.ONE, 0.25)


func set_jam(on: bool) -> void:
	_jam_marker.visible = on
