extends Node
## 遊戲的主流程：處理輸入，把規則（run_state.gd）的結果用場景（world.gd）和介面（hud.gd）演出來。
##
## 畫面先畫在 640×360 的小畫面裡，再用最近點放大到整個視窗，做出低解析度的質感。
## 階段：title（主畫面）→ place（擺零件）→ 點火 → pick（選零件）→ 下一回合 … → won / lost。
## 主畫面、設定、暫停的選單在 menu.gd；存檔與設定在 save_store.gd（每個小時開始時自動存檔）。

const Parts = preload("res://scripts/parts.gd")
const Board = preload("res://scripts/board.gd")
const RunState = preload("res://scripts/run_state.gd")
const Bot = preload("res://scripts/bot.gd")
const World = preload("res://scripts/world.gd")
const Hud = preload("res://scripts/hud.gd")
const T = preload("res://scripts/texts.gd")
const DebugTools = preload("res://scripts/debug_tools.gd")
const Menu = preload("res://scripts/menu.gd")
const SaveStore = preload("res://scripts/save_store.gd")

const VIEW := Vector2i(640, 360)
const VIEW_FRONT := Vector2i(1280, 720)   # 零件那一層用完整的解析度，所以零件比背景清楚
const START_PAN := 2.2                     # 開局時鏡頭從鐘面搖到工作桌要幾秒
const HOVER_HAND_PX := 24.0      # 游標離桌上零件多近算是指到
const HOVER_CELL_PX := 19.0
const TOUCH_REACH := 1.35        # 觸控時，手指比游標粗，指到的範圍放大
const DRAG_PX := 8.0             # 按住拖超過這麼遠才算拖曳

var view: SubViewport            # 背景層（機房），640×360
var view_front: SubViewport      # 前景層（零件），1280×720、底是透明的，疊在背景上面
var world: World
var hud: Hud
var state: RunState
var phase := "title"
var busy := false                # 正在演出，暫時不接受操作
var speed := 1.0                 # 演出的速度倍率（測試時加快）
var run_seed := 0

var nodes := {}                  # 零件 uid → 場景裡的節點
var offer_nodes: Array = []      # 選零件時木箱裡的三個節點
var held_uid := -1               # 現在拿在手上的零件
var hover_cell := -1
var hover_uid := -1              # 游標指到的桌上零件
var hover_offer := -1
var hover_boiler := false
var hover_locked := false        # 截圖時用：不要讓游標改掉指定的指向
var shown_score := 0
var note := ""                   # 暫時顯示在下方黑邊的提醒
var _note_until := 0.0
var _press_pos := Vector2.ZERO
var _pressing := false
var _armed_until := 0.0          # 點火要按兩次：第一次按下後，在這個時間之前再按一次才會點火
var key_mode := false            # 最後一次是用鍵盤或手把操作（游標改用方向鍵移動）
var key_cell := 10               # 鍵盤游標所在的格子（一開始在鍋爐前面那格）
var key_offer := 1
var key_zone := "board"          # 鍵盤、手把的游標在哪一區："board" 面板、"hand" 桌上那一排
var key_hand := 0                # 游標在桌上那一排的第幾個
var _stick := Vector2i.ZERO      # 左搖桿現在推的方向（推到底才算）
var _stick_next := 0.0           # 一直推著時，下一次再移動一格的時間
var menus: Menu                  # 主畫面、設定、暫停選單
var _brightness: ShaderMaterial   # 蓋在整個畫面上的亮度 shader
var _stick_ready := {}           # 每支手把的搖桿有沒有回到中間過。有些手把在網頁上沒動時就回報 -1，不擋掉的話游標會一直往角落跑
var picked: Array[int] = []      # 選零件時已經選取的位置
var read_offer := -1             # 最後點到的零件（下方黑邊顯示它的說明；手機沒有游標，靠這個）
var preview_on := false          # 正在預覽滑動後的樣子（按上方的預覽按鈕切換，鍵盤是 V）
var _lamps_preview := false      # 燈號目前是不是畫在「滑動之後」的位置
var _preview := {}               # run_state.preview() 的結果，盤面有變動時重算
var _audio := {}
var _players: Array[AudioStreamPlayer] = []


func _ready() -> void:
	view = SubViewport.new()
	view.size = VIEW
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	view.canvas_item_default_texture_filter = Viewport.DEFAULT_CANVAS_ITEM_TEXTURE_FILTER_NEAREST
	add_child(view)
	world = World.new()
	view.add_child(world)
	# 前景層：和背景同一個 3D 世界、同一個鏡頭位置，但只畫零件那一層，而且用完整的解析度。
	# 背景那一層算出來的畫面（加上霧氣和顆粒）貼在前景鏡頭最後面的一大片板子上，零件就畫在它前面。
	view_front = SubViewport.new()
	view_front.size = VIEW_FRONT
	view_front.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	view_front.world_3d = view.find_world_3d()
	add_child(view_front)
	var front_camera := Camera3D.new()
	front_camera.fov = World.CAM_FOV
	front_camera.near = 0.3
	front_camera.far = 80.0
	front_camera.cull_mask = World.FRONT
	front_camera.environment = world.environment()
	view_front.add_child(front_camera)
	front_camera.make_current()
	var post := ShaderMaterial.new()
	post.shader = load("res://shaders/bg_post.gdshader")
	post.set_shader_parameter("bg_tex", view.get_texture())
	post.set_shader_parameter("bg_size", Vector2(VIEW))
	var backdrop := MeshInstance3D.new()
	var quad := QuadMesh.new()
	var far := 70.0
	var tall := 2.0 * far * tan(deg_to_rad(World.CAM_FOV) * 0.5) * 1.1
	quad.size = Vector2(tall * 16.0 / 9.0, tall)
	backdrop.mesh = quad
	backdrop.material_override = post
	backdrop.position = Vector3(0.0, 0.0, -far)
	backdrop.layers = World.FRONT
	backdrop.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	front_camera.add_child(backdrop)
	world.front_camera = front_camera
	world.bg_material = post
	world.set_pose("title")
	var screen := TextureRect.new()
	screen.texture = view_front.get_texture()
	screen.stretch_mode = TextureRect.STRETCH_SCALE
	screen.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	screen.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_brightness = ShaderMaterial.new()
	_brightness.shader = load("res://shaders/brightness.gdshader")
	screen.material = _brightness
	add_child(screen)
	# 介面直接畫在視窗上（1280×720），字才夠大、夠清楚。
	hud = Hud.new()
	add_child(hud)
	menus = Menu.new()
	menus.main = self

	T.load_settings()
	var args := OS.get_cmdline_user_args()
	# 自動測試和示範不要把「教過了」寫進設定檔，不然真的玩家會看不到教學。
	for flag in ["--autotest", "--sim", "--demo", "--shot"]:
		if args.has(flag):
			T.save_enabled = false
	if args.has("--zh"):
		T.lang = "zh"
	hud.touch = DisplayServer.is_touchscreen_available() or args.has("--touch")
	if args.has("--fast"):
		speed = 6.0                     # 測試用：演出快轉
	var i := args.find("--seed")
	run_seed = int(args[i + 1]) if (i >= 0 and i + 1 < args.size()) else int(Time.get_unix_time_from_system())
	var tools := DebugTools.new()
	tools.main = self
	add_child(tools)
	SaveStore.apply_settings(_brightness)
	_start_ambience()
	_enter_title()
	_warm_up()


## 主畫面出現後，背地裡把遊戲中會用到的模型、材質先畫一次（免得開局卡頓）。
## 暖機時畫面會頓幾下，所以這段時間選單先不出現，顯示「載入中」，玩家就不會覺得卡。
func _warm_up() -> void:
	menus.locked = true
	await world.warm_up()
	menus.locked = false


func _wait(seconds: float) -> void:
	await get_tree().create_timer(seconds / speed).timeout


# ---------------------------------------------------------------- 主畫面、開始、結束

func _enter_title() -> void:
	_clear_scene()
	state = null
	phase = "title"
	busy = false
	world.set_pose("title")
	world.set_clock(21.0 + 59.0 / 60.0)
	hud.title_mode = true
	hud.banner = T.t("DAWNWORKS")
	hud.banner_sub = T.t("Every hour, the machine shifts.")
	hud.banner_color = Hud.AMBER
	hud.show_status = false
	hud.info_title = ""
	hud.info_text = ""
	menus.open("title")


## 把場景裡上一班留下的東西都收掉（零件、木箱、箭頭、燈號、天亮）。
func _clear_scene() -> void:
	for uid in nodes:
		nodes[uid].queue_free()
	nodes.clear()
	for node in offer_nodes:
		node.queue_free()
	offer_nodes = []
	picked = []
	held_uid = -1
	preview_on = false
	world.show_crate(false)
	world.hide_segments()
	world.set_dawn(0.0)
	world.set_arrows([])
	world.set_cell_lamps({})
	world.set_jam(false)
	world.set_boiler_running(false)
	world.set_fire(0.15)
	world.set_lamp(1.0)
	hud.banner = ""
	hud.banner_sub = ""
	hud.tags = []
	hud.top_center = ""


## 開始新的一班。from_title 為 true 時鏡頭從鐘面搖到工作桌。
func start_run(from_title: bool) -> void:
	busy = true
	phase = "start"                 # 開局演出中（鏡頭搖向工作桌）：已經可以暫停
	menus.close()
	_clear_scene()
	hud.title_mode = false
	state = RunState.new()
	state.start(run_seed)
	run_seed += 1
	if from_title:
		await world.move_camera("game", START_PAN / speed).finished
	else:
		world.set_pose("game")
	await _begin_round()


## 從存檔繼續：回到存檔那個小時的開頭（那個小時裡已經擺的零件不會留著）。
func continue_run() -> void:
	var loaded := RunState.new()
	if not loaded.from_save(SaveStore.read_run()):
		SaveStore.clear_run()
		menus.open("title")
		_say(T.t("The saved night could not be read."))
		return
	busy = true
	phase = "start"
	menus.close()
	_clear_scene()
	hud.title_mode = false
	state = loaded
	await world.move_camera("game", START_PAN / speed).finished
	await _show_round()


## 重看教學：把「教過了」的旗標都清掉。
func reset_tutorial() -> void:
	for flag in ["tut_basic", "tut_pick", "tut_shift"]:
		T.set_flag(flag, false)
	_sfx("ui")


func _lose() -> void:
	phase = "lost"
	SaveStore.clear_run()
	SaveStore.record(state.round_no, false)
	world.set_fire(0.05)
	world.set_lamp(1.0)
	world.set_boiler_running(false)
	hud.banner = T.t("THE CLOCK STOPPED AT %s") % state.hour()
	hud.banner_sub = T.t("Score %d, target %d.  Click to try another night.") % [state.score, state.target()]
	hud.banner_color = Hud.WHITE
	busy = false


func _win() -> void:
	phase = "won"
	SaveStore.clear_run()
	SaveStore.record(state.round_no, true)
	world.set_arrows([])
	world.set_clock(6.0)
	var tween := create_tween()
	tween.tween_method(world.set_dawn, 0.0, 1.0, 4.0 / speed)
	world.play_fx("steam_puff", world.boiler_pos + Vector3(1.0, 3.5, 1.0), 5.0, 1.6)
	await _wait(2.5)
	hud.banner = "06:00"
	hud.banner_sub = T.t("Dawn. The clock runs again.  Click to work another night.")
	hud.banner_color = Hud.AMBER
	busy = false


# ---------------------------------------------------------------- 回合

func _begin_round() -> void:
	busy = true
	state.begin_round()
	SaveStore.write_run(state)
	await _show_round()


## 演出一個小時的開頭：新的一個小時，或從存檔繼續。
func _show_round() -> void:
	busy = true
	phase = "place"
	key_zone = "board"
	if state.round_no == 1 and not T.get_flag("tut_basic"):
		for k in state.hand.size():
			if Parts.kind(state.hand[k]) == "gear":
				key_zone = "hand"
				key_hand = k
				break
	shown_score = 0
	hud.show_status = true
	hud.top_center = ""
	hud.tags = []
	world.set_fire(0.15)
	world.set_boiler_running(false)
	world.set_boiler_row(state.board.boiler_row)
	world.set_jam(state.board.jam_center)
	world.set_clock(float(state.round_no) + 21.0)
	if state.round_no > 1:
		_sfx("hour", 1.0, -4.0)
	_sync_nodes()
	_refresh_power()
	world.set_arrows(state.shifts)
	world.set_lamp(0.12 if state.fault == "blackout" else 1.0)
	if state.fault != "":
		hud.banner = T.t(str(RunState.FAULTS[state.fault].name))
		hud.banner_sub = T.t(str(RunState.FAULTS[state.fault].desc))
		hud.banner_color = Hud.AMBER
		await _wait(2.2)
		hud.banner = ""
		hud.banner_sub = ""
	else:
		await _wait(0.5)
	busy = false


## 讓場景裡的零件節點和規則裡的狀態一致：多的做出來，少的讓它掉下去。
func _sync_nodes() -> void:
	var seen := {}
	for i in state.board.cells.size():
		var part = state.board.cells[i]
		if part == null:
			continue
		seen[part.uid] = true
		var node := _node_for(part, world.cell_pos(i) + Vector3(0, 0, 2.0))
		node.set_meta("cell", i)
		node.set_meta("slot", -1)
	for k in state.hand.size():
		var part: Dictionary = state.hand[k]
		seen[part.uid] = true
		var node := _node_for(part, world.hand_pos(k, state.hand.size()) + Vector3(0, 5.0, 0))
		node.set_meta("cell", -1)
		node.set_meta("slot", k)
	_drop_missing()


## 已經不在盤上也不在桌上的零件（被換掉、被推出盤外、收回袋子）：讓它掉下去消失。
func _drop_missing() -> void:
	var seen := {}
	for part in state.board.parts():
		seen[part.uid] = true
	for part in state.hand:
		seen[part.uid] = true
	for uid in nodes.keys():
		if seen.has(uid):
			continue
		var gone: Node3D = nodes[uid]
		nodes.erase(uid)
		if held_uid == uid:
			held_uid = -1
		# 掉到地上：往下掉、往鏡頭這邊翻出去，然後消失。
		var tween := gone.create_tween()
		tween.set_parallel(true)
		tween.tween_property(gone, "position", gone.position + Vector3(0.0, -9.0, 2.5), 0.7 / speed).set_ease(Tween.EASE_IN).set_trans(Tween.TRANS_QUAD)
		tween.tween_property(gone, "rotation:x", gone.rotation.x - 2.5, 0.7 / speed)
		tween.chain().tween_callback(gone.queue_free)


func _node_for(part: Dictionary, spawn_at: Vector3) -> Node3D:
	if nodes.has(part.uid):
		return nodes[part.uid]
	var node := world.make_part(part)
	node.position = spawn_at
	world.add_child(node)
	nodes[part.uid] = node
	return node


## 擺放階段的提示：點火時（盤面滑動之後）會接到動力的零件，它那一格的燈會亮。
## 停電（故障）時沒有這個提示，也不能預覽，玩家要自己在腦中推。
func _refresh_power() -> void:
	_preview = state.preview() if state.hints_visible() else {}
	for uid in nodes:
		var node: Node3D = nodes[uid]
		if int(node.get_meta("cell")) >= 0:
			world.set_glow(node, 0.0)
		world.set_rusted(node, state.board.rusted.has(uid))
		# 擺放階段齒輪不轉，只有點火之後才轉。
		world.set_running(node, 0.0)
	_refresh_lamps()


## 更新每一格的通電燈號。平常燈亮在零件現在的位置；預覽時零件已經移到滑動後的位置，燈也跟過去。
func _refresh_lamps() -> void:
	var lit := {}
	if phase == "place" and not _preview.is_empty():
		for i in state.board.cells.size():
			var part = state.board.cells[i]
			if part == null or not _preview.powered.has(int(part.uid)):
				continue
			lit[int(_preview.where[int(part.uid)]) if preview_on else i] = true
	world.set_cell_lamps(lit)


func _process(delta: float) -> void:
	_read_stick()
	hud.corner_label = "" if phase == "title" else T.t("MENU")
	menus.update_hud()
	if phase == "title":
		var records := SaveStore.records_text()
		hud.info_title = T.t("BEST") if records != "" else ""
		hud.info_text = records
		if note != "" and Time.get_ticks_msec() / 1000.0 < _note_until:
			hud.info_title = ""
			hud.info_text = note
	hud.lang_hot = hud.lang_rect.has_point(_mouse_window())
	hud.preview_hot = hud.preview_rect.has_point(_mouse_window())
	hud.main_hot = hud.main_rect.has_point(_mouse_window())
	if not _can_preview():
		preview_on = false
	# 右下角的按鈕：擺放時是「點火」和「預覽滑動」，選零件時是「帶走這 3 個」。
	hud.main_label = ""
	hud.main_blink = false
	hud.preview_label = ""
	hud.preview_active = false
	if state != null and not busy:
		if phase == "pick":
			var need := state.picks_needed()
			var full := picked.size() == need
			hud.main_label = T.t("TAKE THESE %d") % need if full else T.t("PICKED %d / %d") % [picked.size(), need]
			hud.main_solid = full
		elif phase == "place":
			var armed := Time.get_ticks_msec() / 1000.0 < _armed_until
			hud.main_label = T.t("PRESS AGAIN") if armed else T.t("IGNITE")
			hud.main_solid = true
			hud.main_blink = armed
			if _can_preview():
				hud.preview_label = T.t("BACK TO NOW" if preview_on else "PREVIEW SHIFT")
				hud.preview_active = preview_on
	if preview_on != _lamps_preview:
		_lamps_preview = preview_on
		_refresh_lamps()
	_update_hover()
	_update_layout(delta)
	_update_offers(delta)
	_update_hud()
	_update_focus()
	_update_guide()
	# 手把的按鍵說明：畫在按鈕上和上方中間。
	hud.main_glyph = "Y"
	hud.preview_glyph = "X"
	hud.pad_hints = []
	if hud.pad and not busy and state != null:
		if phase == "pick":
			hud.pad_hints = [["A", T.t("Select")], ["Y", T.t("Take")]]
		elif phase == "place":
			if held_uid >= 0:
				hud.pad_hints = [["A", T.t("Put down")], ["B", T.t("Cancel")], ["LB", ""], ["RB", T.t("Switch")]]
			else:
				hud.pad_hints = [["A", T.t("Pick up")], ["LB", ""], ["RB", T.t("Switch")]]
	# 選單開著：遊戲的按鈕、引導、游標都先收起來。
	if menus.is_open():
		hud.main_label = ""
		hud.preview_label = ""
		hud.guide = ""
		hud.preview_blink = false
		world.set_cursor(-1)
		world.hide_focus()
		world.hide_ghost()
		hud.pad_hints = [["A", T.t("Select")], ["B", T.t("Back")]] if menus.which != "title" else [["A", T.t("Select")]]


## 游標指著的東西用白色角框標出來；拿著零件時，游標那一格上出現它的半透明影子。
func _update_focus() -> void:
	if busy or state == null or preview_on:
		world.hide_focus()
		world.hide_ghost()
		return
	if phase == "pick" and hover_offer >= 0 and hover_offer < offer_nodes.size():
		world.set_focus(offer_nodes[hover_offer].position, 1.18 * offer_nodes[hover_offer].scale.x, World.OFFER_TILT)
	elif phase == "place" and hover_uid >= 0 and nodes.has(hover_uid):
		var node: Node3D = nodes[hover_uid]
		world.set_focus(node.position, 1.25 * node.scale.x, World.HAND_TILT)
	elif phase == "place" and hover_cell >= 0 and (key_mode or held_uid >= 0 or state.board.cells[hover_cell] != null):
		world.set_focus(world.cell_pos(hover_cell) + Vector3(0.0, 0.0, 0.5), 1.04)
	else:
		world.hide_focus()
	if phase == "place" and held_uid >= 0 and hover_cell >= 0 and nodes.has(held_uid):
		world.show_ghost(nodes[held_uid].get_meta("part"), hover_cell, state.can_put(hover_cell) != "")
	else:
		world.hide_ghost()


## 開局引導。第一個小時一步一步教：放齒輪、再接一個、點火。第一次選零件、第一次滑動時各說明一次。
## 教過的就記在設定檔裡，下次不再出現（F8 可以重設）。看的是盤面的狀態，玩家照自己的方式做也會往下走。
func _update_guide() -> void:
	hud.guide = ""
	hud.preview_blink = false
	var target := -1
	if state != null and not busy:
		if phase == "place" and state.round_no == 1 and not T.get_flag("tut_basic"):
			var powered := 0 if _preview.is_empty() else (_preview.powered as Dictionary).size()
			if powered == 0:
				hud.guide = T.t("Hang a GEAR by the boiler.")
				target = Board.idx(state.board.boiler_row, 0)
			elif powered == 1:
				hud.guide = T.t("Add a gear next to it.")
				target = _guide_next_cell()
			else:
				hud.guide = T.t("Press IGNITE to score.")
				hud.main_blink = true
		elif phase == "place" and not state.shifts.is_empty() and state.hints_visible() and not T.get_flag("tut_shift"):
			hud.guide = T.t("Rows slide! Try PREVIEW.")
			hud.preview_blink = not preview_on
		elif phase == "pick" and not T.get_flag("tut_pick"):
			hud.guide = T.t("Pick 3. Point to read each.")
	# 要放的格子：琥珀色的框一閃一閃。
	var blink := int(Time.get_ticks_msec() / 400.0) % 2 == 0
	world.set_cursor(target if (target >= 0 and blink) else -1)


## 已經接到動力的零件旁邊，找一個空格給玩家接下一個（先找右邊）。
func _guide_next_cell() -> int:
	for i in state.board.cells.size():
		var part = state.board.cells[i]
		if part == null or not (_preview.powered as Dictionary).has(int(part.uid)):
			continue
		@warning_ignore("integer_division")
		var r := i / Board.N
		var c := i % Board.N
		for d in [Vector2i(0, 1), Vector2i(1, 0), Vector2i(-1, 0), Vector2i(0, -1)]:
			var rr: int = r + d.x
			var cc: int = c + d.y
			if rr < 0 or rr >= Board.N or cc < 0 or cc >= Board.N:
				continue
			var j := Board.idx(rr, cc)
			if state.board.cells[j] == null:
				return j
	return -1


## 左搖桿：推到底移動一格，一直推著會連續移動（先等久一點，之後變快）。
func _read_stick() -> void:
	var v := Vector2.ZERO
	for id in Input.get_connected_joypads():
		var axis := Vector2(Input.get_joy_axis(id, JOY_AXIS_LEFT_X), Input.get_joy_axis(id, JOY_AXIS_LEFT_Y))
		if axis.length() < 0.25:
			_stick_ready[id] = true          # 搖桿回到中間過，之後推動才算數
		if not _stick_ready.get(id, false):
			continue
		if axis.length() > v.length():
			v = axis
	var dir := Vector2i.ZERO
	if v.length() > 0.6:
		dir = Vector2i(signi(roundi(v.x)), 0) if absf(v.x) > absf(v.y) else Vector2i(0, signi(roundi(v.y)))
	var now := Time.get_ticks_msec() / 1000.0
	if dir == Vector2i.ZERO:
		_stick = dir
		return
	if dir != _stick:
		_stick = dir
		_stick_next = now + 0.38
	elif now >= _stick_next:
		_stick_next = now + 0.13
	else:
		return
	hud.pad = true
	_key_action({Vector2i(0, -1): "up", Vector2i(0, 1): "down", Vector2i(-1, 0): "left", Vector2i(1, 0): "right"}[dir])


## 每個零件平順地移到它該在的位置：牆上的格子、桌上、或跟著游標。
func _update_layout(delta: float) -> void:
	if state == null:
		return
	var blend := 1.0 - exp(-14.0 * delta * speed)
	var hand_scale := world.hand_scale(state.hand.size())
	for uid in nodes:
		var node: Node3D = nodes[uid]
		var part: Dictionary = node.get_meta("part")
		var cell := int(node.get_meta("cell"))
		var target := Vector3.ZERO
		var tilt := 0.0
		var odd := false             # 這一格的列加欄是奇數：底座齒輪要轉半個齒，才和隔壁咬合
		var scale := 1.0
		if cell >= 0:
			var shown := cell
			var push := Vector3.ZERO
			if preview_on and phase == "place" and not _preview.is_empty():
				# 預覽：先把零件移到滑動之後的位置給玩家看。被推出盤外的停在盤邊外面一格。
				if _preview.where.has(uid):
					shown = int(_preview.where[uid])
				elif _preview.fell.has(uid):
					var fall: Dictionary = _preview.fell[uid]
					shown = int(fall.from)
					push = (Vector3(float(fall.dir), 0.0, 0.0) if fall.axis == "row" else Vector3(0.0, -float(fall.dir), 0.0)) * 0.8 + Vector3(0.0, 0.0, 0.5)
			target = world.cell_pos(shown) + push
			odd = world.cell_odd(shown)
		else:
			# 桌上的零件一律留在桌上。被選中的那個只會發亮，不會飛起來；
			# 要放到哪一格，由牆上的琥珀色框表示。
			target = world.hand_pos(int(node.get_meta("slot")), state.hand.size())
			# 拿著的零件抬高一截、往前一點，和其他零件明顯分開；被指著的稍微浮起。
			if uid == held_uid:
				target += Vector3(0.0, 0.36, 0.35)
			elif uid == hover_uid:
				target += Vector3(0.0, 0.1, 0.1)
			tilt = World.HAND_TILT
			scale = hand_scale
		node.position = node.position.lerp(target, blend)
		node.rotation.x = lerp_angle(node.rotation.x, tilt, blend)
		node.scale = node.scale.lerp(Vector3.ONE * scale, blend)
		world.set_phase(node, odd)
		world.set_shadow(node, cell >= 0 and node.position.z < World.PART_Z + 0.3)
		if cell < 0:
			# 拿在手上的零件：外框變成琥珀色（和選零件時一樣），一眼看得出現在選的是哪個。
			world.set_glow(node, 0.25 if uid == held_uid else (0.18 if uid == hover_uid else 0.0))
			world.set_picked(node, uid == held_uid)
		else:
			world.set_picked(node, false)


## 選零件時：選中的零件往前、往上移一點，黑框變成琥珀色，一眼看得出選了哪幾個。
func _update_offers(delta: float) -> void:
	if phase != "pick" or busy:
		return
	var blend := 1.0 - exp(-16.0 * delta * speed)
	for k in offer_nodes.size():
		var node: Node3D = offer_nodes[k]
		var chosen := picked.has(k)
		var target := world.crate_slot(k) + (Vector3(0.0, 0.3, 0.25) if chosen else (Vector3(0.0, 0.12, 0.1) if k == hover_offer else Vector3.ZERO))
		node.position = node.position.lerp(target, blend)
		node.scale = node.scale.lerp(Vector3.ONE * (1.12 if chosen else 1.0), blend)
		world.set_picked(node, chosen)


# ---------------------------------------------------------------- 游標與操作

## 游標在 640×360 小畫面裡的位置。
func _mouse() -> Vector2:
	var root := get_viewport()
	return root.get_mouse_position() * Vector2(VIEW) / root.get_visible_rect().size


## 游標在視窗（1280×720）裡的位置，用來判斷有沒有點到介面上的按鈕。
func _mouse_window() -> Vector2:
	return get_viewport().get_mouse_position()


## 場景裡的一個位置在視窗（1280×720）上的哪裡。
func _screen_window(at: Vector3) -> Vector2:
	return _screen(at) * get_viewport().get_visible_rect().size / Vector2(VIEW)


func _screen(at: Vector3) -> Vector2:
	return world.camera.unproject_position(at)


func _update_hover() -> void:
	if hover_locked:
		return
	hover_cell = -1
	hover_uid = -1
	hover_offer = -1
	hover_boiler = false
	if busy or state == null or menus.is_open():
		return
	if key_mode:
		if phase == "pick":
			hover_offer = clampi(key_offer, 0, offer_nodes.size() - 1)
		elif phase == "place":
			if key_zone == "hand" and not state.hand.is_empty():
				key_hand = clampi(key_hand, 0, state.hand.size() - 1)
				hover_uid = state.hand[key_hand].uid
			else:
				key_zone = "board"
				hover_cell = key_cell
		return
	var mouse := _mouse()
	var reach := TOUCH_REACH if hud.touch else 1.0
	if phase == "pick":
		var best := 34.0 * reach
		for k in offer_nodes.size():
			var d := _screen(world.crate_slot(k)).distance_to(mouse)
			if d < best:
				best = d
				hover_offer = k
		return
	if phase != "place":
		return
	var best_hand := HOVER_HAND_PX * reach
	for part in state.hand:
		if not nodes.has(part.uid):
			continue
		var d := _screen(world.hand_pos(int(nodes[part.uid].get_meta("slot")), state.hand.size())).distance_to(mouse)
		if d < best_hand:
			best_hand = d
			hover_uid = part.uid
	var best_cell := HOVER_CELL_PX
	for i in state.board.cells.size():
		var d := _screen(world.cell_pos(i)).distance_to(mouse)
		if d < best_cell:
			best_cell = d
			hover_cell = i
	# 鍋爐：用它在畫面上佔的範圍判斷。
	var a := _screen(Vector3(-8.6, 3.2, 2.0))
	var b := _screen(Vector3(-4.6, -3.7, 2.0))
	hover_boiler = hover_cell < 0 and Rect2(a, b - a).abs().has_point(mouse)


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventScreenTouch:
		hud.touch = true              # 有人用手指點了：切到手機的大字版面
		hud.pad = false
	if event is InputEventMouseMotion:
		if (event as InputEventMouseMotion).relative.length() > 2.0:
			key_mode = false
			hud.pad = false
	elif event is InputEventJoypadButton and event.pressed:
		hud.pad = true
		_key_action(JOY_ACTIONS.get((event as InputEventJoypadButton).button_index, ""))
	if event is InputEventMouseButton:
		key_mode = false
		hud.pad = false
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			if mb.pressed:
				_pressing = true
				_press_pos = _mouse()
				_click()
			elif _pressing:
				_pressing = false
				# 拖曳：按住桌上的零件拖到格子上放開，也算放下。
				if _press_pos.distance_to(_mouse()) > DRAG_PX:
					_update_hover()
					_drop_held()
		elif mb.button_index == MOUSE_BUTTON_RIGHT and mb.pressed:
			held_uid = -1
	elif event is InputEventKey and event.pressed and not event.echo:
		if (event as InputEventKey).keycode != KEY_G:
			hud.pad = false
		_key_action(KEY_ACTIONS.get((event as InputEventKey).keycode, ""))


const KEY_ACTIONS := {
	KEY_UP: "up", KEY_W: "up", KEY_DOWN: "down", KEY_S: "down", KEY_LEFT: "left", KEY_A: "left",
	KEY_RIGHT: "right", KEY_D: "right", KEY_SPACE: "use", KEY_ENTER: "ignite", KEY_KP_ENTER: "ignite",
	KEY_Q: "prev", KEY_E: "next", KEY_TAB: "next", KEY_ESCAPE: "escape", KEY_P: "pause", KEY_V: "preview",
	KEY_T: "touch", KEY_G: "pad", KEY_F8: "reset_tutorial",
}
## 手把：A 拿起或放下、B 取消、Y 點火（按兩次）、X 預覽滑動、LB／RB 換桌上的零件、START 暫停選單。
const JOY_ACTIONS := {
	JOY_BUTTON_DPAD_UP: "up", JOY_BUTTON_DPAD_DOWN: "down", JOY_BUTTON_DPAD_LEFT: "left",
	JOY_BUTTON_DPAD_RIGHT: "right", JOY_BUTTON_A: "use", JOY_BUTTON_Y: "ignite", JOY_BUTTON_B: "cancel",
	JOY_BUTTON_LEFT_SHOULDER: "prev", JOY_BUTTON_RIGHT_SHOULDER: "next", JOY_BUTTON_START: "pause",
	JOY_BUTTON_BACK: "pause", JOY_BUTTON_X: "preview",
}


## 鍵盤和手把共用的操作。方向鍵移動游標，use 是放下或拿起，prev / next 換手上的零件，ignite 是點火。
func _key_action(action: String) -> void:
	if action == "touch":
		hud.touch = not hud.touch       # 測試用：在電腦上切換手機的大字版面
		return
	if action == "reset_tutorial":
		reset_tutorial()
		return
	if action == "pad":
		hud.pad = not hud.pad           # 測試用：在電腦上看手把的按鍵提示
		return
	if menus.is_open():
		menus.action(action)
		return
	# Esc：手上拿著零件或正在預覽時是取消，不然打開暫停選單。
	if action == "escape":
		action = "cancel" if (held_uid >= 0 or preview_on) else "pause"
	if action == "pause":
		menus.open_pause()
		return
	if action == "preview":
		_toggle_preview()
		return
	if preview_on and action != "":
		preview_on = false
		return
	if action == "" or busy:
		return
	key_mode = true
	if phase in ["won", "lost"]:
		if action in ["use", "ignite"]:
			start_run(false)
		return
	if phase == "pick":
		# 箱子是兩排、每排三個。
		match action:
			"left":
				key_offer = maxi(key_offer - 1, 0)
			"right":
				key_offer = mini(key_offer + 1, offer_nodes.size() - 1)
			"up":
				key_offer = key_offer - 3 if key_offer >= 3 else key_offer
			"down":
				key_offer = key_offer + 3 if key_offer + 3 < offer_nodes.size() else key_offer
			"use":
				_toggle_pick(key_offer)
			"ignite":
				_confirm_pick()
		return
	if phase != "place":
		return
	if state.hand.is_empty():
		key_zone = "board"
	if key_zone == "hand":
		_hand_action(action)
		return
	@warning_ignore("integer_division")
	var r := key_cell / Board.N
	var c := key_cell % Board.N
	match action:
		"up":
			r = maxi(r - 1, 0)
		"down":
			if r == Board.N - 1 and not state.hand.is_empty():
				# 從面板最下面再往下：走到桌上那一排，停在最靠近的零件上
				_enter_hand_row()
				return
			r = mini(r + 1, Board.N - 1)
		"left":
			c = maxi(c - 1, 0)
		"right":
			c = mini(c + 1, Board.N - 1)
		"prev", "next":
			_cycle_held(1 if action == "next" else -1)
		"cancel":
			held_uid = -1
		"ignite":
			_ignite_pressed()
		"use":
			hover_cell = key_cell
			if held_uid >= 0:
				_drop_held()
			elif state.board.cells[key_cell] != null and state.can_take(key_cell):
				_take(key_cell)
			elif not state.hand.is_empty():
				_enter_hand_row()
				return
	key_cell = Board.idx(r, c)
	key_cell = Board.idx(r, c)


## 游標在桌上那一排時的操作：左右換零件、A 拿起（然後游標回到面板）、往上回到面板。
func _hand_action(action: String) -> void:
	match action:
		"left":
			key_hand = maxi(key_hand - 1, 0)
		"right":
			key_hand = mini(key_hand + 1, state.hand.size() - 1)
		"up", "cancel":
			if action == "cancel" and held_uid >= 0:
				held_uid = -1
			else:
				key_zone = "board"
		"prev", "next":
			_cycle_held(1 if action == "next" else -1)
		"ignite":
			_ignite_pressed()
		"use":
			var uid: int = state.hand[clampi(key_hand, 0, state.hand.size() - 1)].uid
			held_uid = -1 if uid == held_uid else uid
			if held_uid >= 0:
				key_zone = "board"           # 拿起來之後回到面板上剛才那一格，選要放哪裡
				_sfx("take")


## 從面板走到桌上那一排：停在畫面上最靠近游標那一格的零件上。
func _enter_hand_row() -> void:
	key_zone = "hand"
	var x := world.cell_pos(key_cell).x
	var best := 1e9
	for k in state.hand.size():
		var d := absf(world.hand_pos(k, state.hand.size()).x - x)
		if d < best:
			best = d
			key_hand = k


## LB、RB：直接換拿著的零件，不用移動游標。
func _cycle_held(step: int) -> void:
	if state.hand.is_empty():
		return
	var k := _hand_index(held_uid)
	k = 0 if k < 0 else posmod(k + step, state.hand.size())
	held_uid = state.hand[k].uid
	key_hand = k
	_sfx("ui")


## 點火要按兩次，免得不小心按到就把這一班賠掉。
func _ignite_pressed() -> void:
	if phase != "place" or busy:
		return
	var now := Time.get_ticks_msec() / 1000.0
	if now < _armed_until:
		_armed_until = 0.0
		_ignite()
	else:
		_armed_until = now + 4.0
		_sfx("ui")


## 這回合可不可以預覽滑動：要在擺放階段、有排會滑動、而且不是停電。
func _can_preview() -> bool:
	return phase == "place" and not busy and state != null and not state.shifts.is_empty() and state.hints_visible()


func _toggle_preview() -> void:
	if not _can_preview():
		preview_on = false
		return
	preview_on = not preview_on
	held_uid = -1
	_sfx("ui")


## 切換英文／繁體中文，並把已經顯示在畫面上的大字換成新的語言。
func _toggle_language() -> void:
	T.toggle()
	_sfx("ui")
	match phase:
		"title":
			hud.banner = T.t("DAWNWORKS")
			hud.banner_sub = T.t("Every hour, the machine shifts.")
		"lost":
			hud.banner = T.t("THE CLOCK STOPPED AT %s") % state.hour()
			hud.banner_sub = T.t("Score %d, target %d.  Click to try another night.") % [state.score, state.target()]
		"won":
			hud.banner_sub = T.t("Dawn. The clock runs again.  Click to work another night.")


func _click() -> void:
	# 左上角的選單鈕（只有遊戲中才有）。
	if hud.lang_rect.has_area() and hud.lang_rect.has_point(_mouse_window()):
		if not menus.is_open():
			menus.open_pause()
		else:
			menus.back()
		return
	if menus.is_open():
		menus.click()
		return
	if hud.preview_rect.has_point(_mouse_window()):
		_toggle_preview()
		return
	if hud.main_rect.has_point(_mouse_window()):
		# 右下角的主要按鈕：選零件時是「帶走」，擺放時是「點火」（要按兩次）。
		if phase == "pick":
			if picked.size() == state.picks_needed():
				_confirm_pick()
			else:
				_say(T.t("Pick %d parts first.") % state.picks_needed())
		elif phase == "place":
			preview_on = false
			_ignite_pressed()
		return
	if busy:
		return
	# 預覽中點其他地方：先回到現在的樣子，這一下不做別的事，免得點到的位置和看到的不一樣。
	if preview_on:
		preview_on = false
		return
	_update_hover()
	match phase:
		"won", "lost":
			start_run(false)
		"pick":
			if hover_offer >= 0:
				_toggle_pick(hover_offer)
		"place":
			if hover_uid >= 0:
				# 再點一次已經選中的零件就是放下它。
				held_uid = -1 if hover_uid == held_uid else hover_uid
			elif hover_cell >= 0:
				if held_uid >= 0:
					_drop_held()
				elif state.board.cells[hover_cell] != null:
					_take(hover_cell)
			else:
				held_uid = -1


func _hand_index(uid: int) -> int:
	for k in state.hand.size():
		if state.hand[k].uid == uid:
			return k
	return -1


func _drop_held() -> void:
	if phase != "place" or busy or held_uid < 0 or hover_cell < 0:
		return
	var how := state.can_put(hover_cell)
	if how == "":
		var old = state.board.cells[hover_cell]
		if old != null and state.placed_now.has(old.uid):
			_say(T.t("Pick that part up first."))
		elif state.fault == "oil":
			_say(T.t("OIL LEAK: use an empty socket."))
		else:
			_say(T.t("That socket cannot be used this hour."))
		return
	if state.place(_hand_index(held_uid), hover_cell):
		held_uid = -1
		_sfx("drop" if how == "replace" else "place", randf_range(0.92, 1.08))
		_sync_nodes()
		_refresh_power()


## 點牆上的零件：這個小時剛放的可以拿回來；之前留下的拆不掉。
func _take(cell: int) -> void:
	var part: Dictionary = state.board.cells[cell]
	if not state.take(cell):
		_say(T.t("Old parts stay. Hang a new part over one to replace it."))
		return
	held_uid = part.uid
	_sfx("take")
	_sync_nodes()
	_refresh_power()


## 機房的環境聲：一直循環，音量很小。沒有檔案就不出聲。
func _start_ambience() -> void:
	var path := "res://assets/audio/ambience.ogg"
	if not ResourceLoader.exists(path):
		return
	var stream := load(path) as AudioStreamOggVorbis
	if stream == null:
		return
	stream.loop = true
	var player := AudioStreamPlayer.new()
	player.stream = stream
	player.volume_db = -14.0
	add_child(player)
	player.play()


## 播放音效。檔案放在 assets/audio/<名稱>.ogg 或 .wav；沒有檔案就不出聲。
func _sfx(sound: String, pitch := 1.0, volume_db := 0.0) -> void:
	if not _audio.has(sound):
		_audio[sound] = null
		for ext in ["ogg", "wav", "mp3"]:
			var path := "res://assets/audio/%s.%s" % [sound, ext]
			if ResourceLoader.exists(path):
				_audio[sound] = load(path)
				break
	var stream: AudioStream = _audio[sound]
	if stream == null:
		return
	var player: AudioStreamPlayer = null
	for candidate in _players:
		if not candidate.playing:
			player = candidate
			break
	if player == null:
		if _players.size() >= 12:
			return
		player = AudioStreamPlayer.new()
		add_child(player)
		_players.append(player)
	player.stream = stream
	player.pitch_scale = pitch
	player.volume_db = volume_db
	player.play()


func _say(text: String) -> void:
	note = text
	_note_until = Time.get_ticks_msec() / 1000.0 + 3.0


# ---------------------------------------------------------------- 點火

func _ignite() -> void:
	if phase != "place" or busy:
		return
	# 開局引導：點過火，就算教過了。
	if state.round_no == 1:
		T.set_flag("tut_basic")
	if not state.shifts.is_empty():
		T.set_flag("tut_shift")
	busy = true
	held_uid = -1
	preview_on = false
	world.set_cell_lamps({})
	var result: Dictionary = state.ignite()
	world.set_fire(1.0)
	world.play_fx("steam_puff", world.boiler_pos + Vector3(0.8, 5.0, -0.4), 2.4, 1.0 / speed)
	_sfx("ignite")
	await _wait(0.45)
	# 第一步：盤面照預告滑動。整排鏗一聲滑過去，被推出去的零件掉下去。
	if not result.shifts.is_empty():
		for uid in nodes:
			world.set_glow(nodes[uid], 0.0)
			world.set_running(nodes[uid], 0.0)
		world.flash_arrows()
		_sfx("shift")
		world.shake(0.12, 0.45 / speed)
		_sync_nodes()
		for entry in result.shifts:
			for fallen in entry.result.fell_from:
				world.play_fx("steam_puff", world.cell_pos(int(fallen)) + Vector3(0.0, 0.0, 0.6), 1.8, 0.6 / speed)
			for event in entry.result.events:
				if int(event.pts) != 0:
					shown_score += int(event.pts)
					world.popup(world.cell_pos(int(event.cell)), "+%d" % int(event.pts), Hud.AMBER)
					_sfx("tick")
		await _wait(0.9)
		world.set_arrows([])
	else:
		_sync_nodes()   # 桌上沒用到的零件收回袋子
	# 第二步：通電。
	var cell_nodes := {}
	for uid in nodes:
		var cell := int(nodes[uid].get_meta("cell"))
		if cell >= 0:
			cell_nodes[cell] = nodes[uid]
	world.set_boiler_running(true)
	_sfx("gears", 1.0, -6.0)
	await _wait(0.3)
	var tick := 0
	var events: Array = result.events
	var step := clampf(2.8 / maxf(1.0, float(events.size())), 0.08, 0.32)
	for event in events:
		var cell := int(event.cell)
		var node: Node3D = cell_nodes.get(cell)
		if node == null:
			continue
		var part: Dictionary = node.get_meta("part")
		var run_speed := 1.5 * world.cell_direction(cell)      # 相鄰的齒輪反方向轉，轉速都一樣才會一直咬合
		world.set_glow(node, 0.9)
		world.set_running(node, run_speed)
		world.play_trigger(node, run_speed)
		var pts := int(event.pts)
		if pts != 0:
			shown_score += pts
			# 連鎖越長，叮聲的音調越高。
			_sfx("bell" if part.id in ["bell", "chime"] else "tick", minf(0.85 + 0.04 * tick, 1.6))
			tick += 1
			world.popup(world.cell_pos(cell), "+%d" % pts, Hud.AMBER)
			world.play_fx("sparks", world.cell_pos(cell) + Vector3(0.0, 0.0, 0.5), 1.6, 0.5 / speed)
		await _wait(step)
	shown_score = state.score
	await _wait(0.7)
	if not result.passed:
		_sfx("fail")
		_lose()
		return
	_sfx("pass")
	_sfx("steam")
	# 過關：鐘塔裝上一段。
	world.show_segment(state.round_no)
	world.play_fx("steam_puff", world.boiler_pos + Vector3(1.4, 5.2, -0.4), 2.8, 1.2 / speed)
	await _wait(0.6)
	if state.phase == "won":
		await _win()
	else:
		await _enter_pick()


# ---------------------------------------------------------------- 選零件

func _enter_pick() -> void:
	phase = "pick"
	busy = true
	picked = []
	read_offer = -1
	key_offer = 0
	world.set_fire(0.15)
	world.set_boiler_running(false)
	world.show_crate(true)
	offer_nodes = []
	for k in state.offers.size():
		var node := world.make_part(state.offers[k])
		node.position = world.crate_slot(k) + Vector3(0.0, 4.0, 0.0)
		node.rotation.x = World.OFFER_TILT
		world.add_child(node)
		offer_nodes.append(node)
		var drop := node.create_tween()
		drop.tween_property(node, "position", world.crate_slot(k), 0.45 / speed).set_ease(Tween.EASE_OUT).set_trans(Tween.TRANS_QUAD)
	await world.move_camera("pick", 0.7 / speed).finished
	busy = false


## 點箱子裡的零件：選取，再點一次取消。最多選 picks_needed() 個。
func _toggle_pick(index: int) -> void:
	if phase != "pick" or busy or index < 0 or index >= state.offers.size():
		return
	read_offer = index
	if picked.has(index):
		picked.erase(index)
		_sfx("take")
	elif picked.size() < state.picks_needed():
		picked.append(index)
		_sfx("place")
	else:
		_say(T.t("You can only take %d.") % state.picks_needed())


## 帶走選好的零件，回到工作桌，開始下一個小時。
func _confirm_pick() -> void:
	if phase != "pick" or busy or picked.size() != state.picks_needed():
		return
	T.set_flag("tut_pick")
	busy = true
	var taken := {}
	for index in picked:
		taken[index] = state.offers[index]
	state.choose(picked)
	_sfx("ui")
	for k in offer_nodes.size():
		var node: Node3D = offer_nodes[k]
		if taken.has(k):
			# 帶走的零件直接留在桌上，變成下一個小時的零件。
			node.set_meta("cell", -1)
			node.set_meta("slot", 0)
			world.set_glow(node, 0.0)
			world.set_picked(node, false)
			node.scale = Vector3.ONE
			nodes[taken[k].uid] = node
		else:
			node.queue_free()
	offer_nodes = []
	picked = []
	hud.tags = []
	hud.top_center = ""
	world.show_crate(false)
	await world.move_camera("game", 0.6 / speed).finished
	await _begin_round()


# ---------------------------------------------------------------- 介面

func _update_hud() -> void:
	if state == null or not hud.show_status:
		return
	hud.hour = state.hour() if state.round_no > 0 else ""
	hud.target = state.target() if state.round_no > 0 else 0
	hud.score = shown_score
	hud.info_title = ""
	hud.info_text = ""
	hud.info_tags = []
	if phase == "pick":
		var need := state.picks_needed()
		var tags := []
		for k in offer_nodes.size():
			var chosen := picked.has(k)
			tags.append({"pos": _screen_window(world.crate_slot(k)) + Vector2(0.0, 88.0),
					"title": Parts.title(state.offers[k]), "hot": k == hover_offer, "picked": chosen})
			world.set_glow(offer_nodes[k], 0.12 if chosen else (0.2 if k == hover_offer else 0.0))
		hud.tags = tags
		hud.top_center = "" if picked.size() == need else "%s   %d / %d" % [T.t("PICK %d") % need, picked.size(), need]
		# 下方黑邊：游標指到的零件；沒有游標（手機）就顯示最後點到的那個。
		var shown := hover_offer if hover_offer >= 0 else read_offer
		if note != "" and Time.get_ticks_msec() / 1000.0 < _note_until:
			hud.info_title = T.t("NOT ALLOWED")
			hud.info_text = note
		elif shown >= 0 and shown < state.offers.size():
			_show_part(state.offers[shown])
			if state.offers[shown].get("fell", false):
				hud.info_tags.append(T.t("FELL OFF"))
		else:
			var next := state.next_fault()
			if next != "":
				hud.info_title = T.t("NEXT HOUR: %s") % T.t(str(RunState.FAULTS[next].name))
				hud.info_text = T.t(str(RunState.FAULTS[next].desc))
			else:
				hud.info_text = T.t("Tap a part to read it. Take %d to your desk.") % need
		return
	if phase != "place":
		return
	var part = null
	if hover_uid >= 0 and nodes.has(hover_uid):
		part = nodes[hover_uid].get_meta("part")
	elif hover_cell >= 0 and state.board.cells[hover_cell] != null:
		part = state.board.cells[hover_cell]
	elif held_uid >= 0 and nodes.has(held_uid):
		part = nodes[held_uid].get_meta("part")
	if preview_on and not _preview.is_empty():
		hud.info_title = T.t("AFTER THE SHIFT")
		hud.info_text = T.t("The panel as it will be when power flows.")
	elif Time.get_ticks_msec() / 1000.0 < _armed_until:
		hud.info_title = T.t("IGNITE?")
		hud.info_text = T.t("Press again to ignite. One ignition per hour.")
	elif note != "" and Time.get_ticks_msec() / 1000.0 < _note_until:
		# 剛才的操作沒成功時的提醒，要蓋過零件說明，玩家才看得到。
		hud.info_title = T.t("NOT ALLOWED")
		hud.info_text = note
	elif held_uid >= 0 and nodes.has(held_uid):
		var held: Dictionary = nodes[held_uid].get_meta("part")
		_show_part(held)
		hud.info_title = T.t("HOLDING: %s") % Parts.title(held)
	elif part != null:
		_show_part(part)
	elif hover_boiler:
		hud.info_title = T.t("BOILER")
		hud.info_text = T.t("Press IGNITE. The panel shifts, then power flows.")
	elif state.fault != "":
		hud.info_title = T.t(str(RunState.FAULTS[state.fault].name))
		hud.info_text = T.t(str(RunState.FAULTS[state.fault].desc))
	elif state.round_no == 1 and T.get_flag("tut_basic"):
		hud.info_text = T.t("Take a part from the desk and hang it next to the boiler."
				if state.board.ignite(false).powered.is_empty()
				else "Press IGNITE when ready. Reach the target score.")
	elif state.round_no <= 4:
		hud.info_text = T.t("On ignition the arrow's row slides one socket, THEN power flows. A lit lamp means that part will be powered.")


## 在下方黑邊顯示一個零件：名稱、分類標籤、一句說明。
func _show_part(part: Dictionary) -> void:
	hud.info_title = Parts.title(part)
	hud.info_text = Parts.describe(part)
	var list := []
	for tag in Parts.tags(part):
		list.append(T.t(tag))
	hud.info_tags = list


# ---------------------------------------------------------------- 驗收用

## 自動測試：在真正的場景裡讓自動玩家快轉玩完一整班。
func debug_selftest() -> bool:
	speed = 40.0
	await start_run(false)
	var guard := 0
	while phase not in ["won", "lost"] and guard < 12:
		guard += 1
		Bot.place_all(state)
		_sync_nodes()
		_refresh_power()
		await _ignite()
		if phase == "pick":
			picked = Bot.choose(state, "chain")
			await _confirm_pick()
	print("[test] 場景內自動玩到第 %d 回合，結果 %s" % [state.round_no, phase])
	return phase in ["won", "lost"] and state.round_no >= 1


func _snap(folder: String, shot_name: String) -> void:
	for n in 8:
		await get_tree().process_frame
	await RenderingServer.frame_post_draw
	get_viewport().get_texture().get_image().save_png(folder.path_join(shot_name + ".png"))
	print("[shot] ", shot_name)


## 固定畫面的截圖。
func debug_shots(folder: String) -> void:
	await _snap(folder, "01_title")
	world.set_pose("game")
	for n in range(1, 9):
		world.show_segment(n)
	world.set_dawn(1.0)
	world.set_clock(6.0)
	await get_tree().create_timer(1.0).timeout
	await _snap(folder, "00_dawn_all_segments")
	speed = 40.0
	await start_run(false)
	await _wait(1.0)
	await _snap(folder, "02_round1_desk")
	hover_locked = true
	held_uid = state.hand[0].uid
	hover_cell = Board.idx(2, 0)
	await _wait(1.0)
	await _snap(folder, "03_holding")
	held_uid = -1
	hover_cell = -1
	var rounds := 0
	while phase not in ["won", "lost"] and rounds < 8:
		rounds += 1
		Bot.place_all(state)
		_sync_nodes()
		_refresh_power()
		await _wait(2.0)
		await _snap(folder, "r%d_a_placed" % state.round_no)
		if not state.shifts.is_empty() and state.hints_visible():
			preview_on = true
			await _wait(1.5)
			await _snap(folder, "r%d_p_preview" % state.round_no)
			preview_on = false
			await _wait(1.0)
		speed = 1.0
		_ignite()
		await get_tree().create_timer(0.75).timeout
		await _snap(folder, "r%d_b1_shift" % state.round_no)
		await get_tree().create_timer(1.9).timeout
		await _snap(folder, "r%d_b2_power" % state.round_no)
		speed = 40.0
		while busy:
			await get_tree().process_frame
		if phase == "pick":
			await _wait(1.0)
			picked = Bot.choose(state, "bells")
			read_offer = picked[0]
			await _wait(0.5)
			await _snap(folder, "r%d_c_pick" % state.round_no)
			await _confirm_pick()
			await _wait(1.0)
	await _wait(8.0)
	await _snap(folder, "99_result")
	get_tree().quit()


## 展示：自動玩家用正常速度玩一整班，零件一個一個掛上去（搭配 --write-movie 錄影）。
func debug_demo(style: String) -> void:
	await get_tree().create_timer(2.5).timeout
	await start_run(true)
	while phase not in ["won", "lost"]:
		await get_tree().create_timer(1.2).timeout
		var before := {}
		for uid in nodes:
			before[uid] = int(nodes[uid].get_meta("cell"))
		Bot.place_all(state)
		# 自動玩家已經決定好了；畫面上先讓被換掉的零件掉下去，再讓新零件一個一個移過去。
		_drop_missing()
		await get_tree().create_timer(0.4).timeout
		hover_locked = true
		for i in state.board.cells.size():
			var part = state.board.cells[i]
			if part == null or not nodes.has(part.uid) or int(before.get(part.uid, -1)) == i:
				continue
			held_uid = part.uid
			hover_cell = i
			hud.info_title = Parts.title(part)
			await get_tree().create_timer(0.45).timeout
			nodes[part.uid].set_meta("cell", i)
			held_uid = -1
			_sfx("place")
			await get_tree().create_timer(0.2).timeout
		hover_cell = -1
		hover_locked = false
		_sync_nodes()
		_refresh_power()
		await get_tree().create_timer(1.0).timeout
		await _ignite()
		if phase == "pick":
			# 一個一個選給觀眾看，再按「帶走」。
			for index in Bot.choose(state, style):
				read_offer = index
				await get_tree().create_timer(0.7).timeout
				_toggle_pick(index)
			await get_tree().create_timer(0.9).timeout
			await _confirm_pick()
	await get_tree().create_timer(7.0).timeout
	get_tree().quit()
