extends RefCounted
## 暖機：瀏覽器第一次畫某一種材質時要先讀檔、編譯 shader，那一幀會卡住。
## 主畫面出現後，在一個看不見的小畫面裡把遊戲中會用到的東西先畫一次（world.warm_up 呼叫）。

const World = preload("res://scripts/world.gd")
const Parts = preload("res://scripts/parts.gd")

var world: World
var _keep: Array[Node3D] = []    # 暖機畫過的東西（藏起來留著）：材質留著，shader 才不會被釋放、下次又要重新編譯


func _init(owner_world: World) -> void:
	world = owner_world


## 瀏覽器第一次畫某一種材質時要先讀檔、編譯 shader，那一幀會卡住（開局、第一次點火、第一次開箱子最明顯）。
## 主畫面出現之後，在一個看不見的小畫面裡，把遊戲中會用到的模型、材質、特效每一樣畫一次，一幀一樣，
## 這些事就在玩家看主畫面時做完。畫過的東西藏起來留著：材質還在，shader 才不會被釋放、之後又要重新編譯。
func run() -> void:
	if DisplayServer.get_name() == "headless":
		return
	# 等主畫面真的畫出來、送到螢幕上之後才開始，不然主畫面會被拖慢
	await RenderingServer.frame_post_draw
	await RenderingServer.frame_post_draw
	var view := SubViewport.new()
	view.size = Vector2i(128, 72)
	view.world_3d = world.get_viewport().find_world_3d()
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	world.add_child(view)
	var cam := Camera3D.new()
	cam.fov = World.CAM_FOV
	cam.near = 0.3
	cam.far = 80.0
	cam.cull_mask = World.FRONT | World.WARM      # 燈放在前景層，鏡頭要看得到那一層，燈才會照到暖機的東西
	cam.environment = world.environment()
	view.add_child(cam)
	cam.look_at_from_position(World.POSES.game[0], World.POSES.game[1])
	cam.current = true
	for step in _warm_steps():
		if not world.is_inside_tree():
			return
		var node: Node3D = step.call()
		if node == null:
			continue
		node.position = world.cell_pos(12)
		_set_layers(node, World.WARM)
		world.add_child(node)
		await world.get_tree().process_frame
		node.visible = false
		_keep.append(node)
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
		world.load_all_haze()
		return null)
	# 同一種 shader 的東西放在同一幀：所有零件、所有零件的影子、所有牌子、所有特效各一幀
	steps.append(func() -> Node3D: return _warm_group(models.map(func(model: String) -> Node3D: return world.parts.make_model(model))))
	steps.append(func() -> Node3D:
		return _warm_group(models.map(func(model: String) -> Node3D:
			var node := world.parts.make_model(model)
			world.parts.ghostify(node)
			return node)))
	steps.append(func() -> Node3D:
		var badges := []
		for variant in Parts.VARIANTS:
			var badge_path := "res://assets/parts/badge_%s.glb" % variant
			if ResourceLoader.exists(badge_path):
				var badge := (load(badge_path) as PackedScene).instantiate() as Node3D
				world.parts.own_materials(badge)
				badges.append(badge)
		return _warm_group(badges))
	steps.append(func() -> Node3D:
		return _warm_group(["steam_puff", "sparks", "steam_idle", "steam_leak"].map(func(file: String) -> Node3D: return world.fx.sprite(file, 2.0))))
	steps.append(func() -> Node3D: return world.fx.popup_label("+8", World.AMBER))
	var unshaded := StandardMaterial3D.new()
	unshaded.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	var on_top := unshaded.duplicate() as StandardMaterial3D
	on_top.no_depth_test = true
	on_top.render_priority = 10
	var shadow := world.parts.shadow_material()
	for m: Material in [shadow, unshaded, on_top]:
		steps.append(func() -> Node3D:
			var mesh := MeshInstance3D.new()
			mesh.mesh = QuadMesh.new() if m == shadow else BoxMesh.new()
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
