extends Node
## 裝置輸入：把滑鼠、觸控、鍵盤、手把按鈕和搖桿翻成遊戲的動作，交給 main.gd。
##   鍵盤、手把 → main.handle_action("up" / "use" / "ignite" …)
##   滑鼠左鍵 → main.handle_click()；按住拖到格子上放開 → main.drop_dragged()
## 遊戲裡每個動作做什麼，寫在 main.gd 的 handle_action。

const DRAG_PX := 8.0             # 按住拖超過這麼遠才算拖曳（640×360 的畫面座標）

const KEY_ACTIONS := {
	KEY_UP: "up", KEY_W: "up", KEY_DOWN: "down", KEY_S: "down", KEY_LEFT: "left", KEY_A: "left",
	KEY_RIGHT: "right", KEY_D: "right", KEY_SPACE: "use", KEY_ENTER: "ignite", KEY_KP_ENTER: "ignite",
	KEY_Q: "prev", KEY_E: "next", KEY_TAB: "next", KEY_ESCAPE: "escape", KEY_P: "pause", KEY_V: "preview",
	KEY_T: "touch", KEY_G: "pad", KEY_F8: "reset_tutorial",
}
## 手把：A 拿起或放下、B 取消、Y 點火（按兩次）、X 預覽滑動、LB／RB 換桌上的零件、START／BACK 暫停選單。
const JOY_ACTIONS := {
	JOY_BUTTON_DPAD_UP: "up", JOY_BUTTON_DPAD_DOWN: "down", JOY_BUTTON_DPAD_LEFT: "left",
	JOY_BUTTON_DPAD_RIGHT: "right", JOY_BUTTON_A: "use", JOY_BUTTON_Y: "ignite", JOY_BUTTON_B: "cancel",
	JOY_BUTTON_LEFT_SHOULDER: "prev", JOY_BUTTON_RIGHT_SHOULDER: "next", JOY_BUTTON_START: "pause",
	JOY_BUTTON_BACK: "pause", JOY_BUTTON_X: "preview",
}

var main: Node                   # main.gd
var _press_pos := Vector2.ZERO   # 左鍵按下時的位置（判斷是不是拖曳）
var _pressing := false
var _stick := Vector2i.ZERO      # 左搖桿現在推的方向（推到底才算）
var _stick_next := 0.0           # 一直推著時，下一次再移動一格的時間
var _stick_ready := {}           # 每支手把的搖桿有沒有回到中間過。有些手把在網頁上沒動時就回報 -1，不擋掉的話游標會一直往角落跑


func _process(_delta: float) -> void:
	_read_stick()


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventScreenTouch:
		main.hud.touch = true              # 有人用手指點了：切到手機的大字版面
		main.hud.pad = false
	if event is InputEventMouseMotion:
		if (event as InputEventMouseMotion).relative.length() > 2.0:
			main.key_mode = false
			main.hud.pad = false
	elif event is InputEventJoypadButton and event.pressed:
		main.hud.pad = true
		main.handle_action(JOY_ACTIONS.get((event as InputEventJoypadButton).button_index, ""))
	if event is InputEventMouseButton:
		main.key_mode = false
		main.hud.pad = false
		var mb := event as InputEventMouseButton
		if mb.button_index == MOUSE_BUTTON_LEFT:
			if mb.pressed:
				_pressing = true
				_press_pos = main.mouse_view()
				main.handle_click()
			elif _pressing:
				_pressing = false
				# 拖曳：按住桌上的零件拖到格子上放開，也算放下。
				if _press_pos.distance_to(main.mouse_view()) > DRAG_PX:
					main.drop_dragged()
		elif mb.button_index == MOUSE_BUTTON_RIGHT and mb.pressed:
			main.held_uid = -1
	elif event is InputEventKey and event.pressed and not event.echo:
		if (event as InputEventKey).keycode != KEY_G:
			main.hud.pad = false
		main.handle_action(KEY_ACTIONS.get((event as InputEventKey).keycode, ""))


## 左搖桿：推到底才移動一格，一直推著會連續移動（第一次停久一點）。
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
	main.hud.pad = true
	main.handle_action({Vector2i(0, -1): "up", Vector2i(0, 1): "down", Vector2i(-1, 0): "left", Vector2i(1, 0): "right"}[dir])
