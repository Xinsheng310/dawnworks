extends RefCounted
## 選單：主畫面、設定、暫停。記住開著哪個選單、選到哪一項，處理鍵盤、手把和滑鼠的操作。
## 畫面由 hud.gd 畫；要開始、繼續、回主畫面時呼叫 main.gd。

const T = preload("res://scripts/texts.gd")
const SaveStore = preload("res://scripts/save_store.gd")

var main: Node                   # main.gd（開始一晚、播放音效、讀游標位置）
var which := ""                  # 開著的選單：""（沒有）、"title" 主畫面、"settings" 設定、"pause" 暫停
var _from := ""                  # 設定是從哪個選單打開的，關掉時回到那裡
var _armed := ""                 # 要按兩次的選項（會蓋掉存檔的「新的一晚」、「重開這一晚」）第一次按下的是哪一項
var _armed_until := 0.0
var _tutorial_reset := false     # 剛按過「重看教學」（選項旁邊顯示已重設）
var _save_hour := ""             # 存檔停在幾點，空字串是沒有存檔
var _mouse := Vector2(-1.0, -1.0)   # 上一次看到的滑鼠位置
var locked := false              # 剛打開遊戲、還在暖機：選單先不出現，也不接受操作


func is_open() -> bool:
	return which != ""


func open(menu: String) -> void:
	var back_to := 0
	# 從設定回來：游標停在「設定」那一項
	if which == "settings":
		var list := _entries_for(menu)
		for k in list.size():
			if list[k].id == "settings":
				back_to = k
	if menu == "title":
		_save_hour = SaveStore.saved_hour()
		Engine.time_scale = 1.0
	which = menu
	main.hud.menu_index = back_to
	_armed = ""
	_tutorial_reset = false


func close() -> void:
	which = ""
	main.hud.menu_items = []
	Engine.time_scale = 1.0


## 遊戲中打開暫停選單。演出中也可以：把時間停住（計時器、tween、動畫都跟著 Engine.time_scale），
## 關掉選單時再讓時間繼續走，演出從停下的地方接著播。
func open_pause() -> void:
	if is_open() or main.state == null or main.phase not in ["start", "place", "pick", "won", "lost"]:
		return
	main.held_uid = -1
	main.preview_on = false
	_from = ""
	main.audio.play("ui")
	open("pause")
	Engine.time_scale = 0.0


## 每一幀把選單交給 hud 畫，滑鼠有移動才跟著改選到的項目。
func update_hud() -> void:
	var hud = main.hud
	hud.loading = locked and is_open()
	hud.menu_items = _entries_for(which) if is_open() and not locked else []
	hud.menu_center = which == "pause" or (which == "settings" and _from == "pause")
	hud.menu_title = (T.t("PAUSED") if which == "pause" else T.t("SETTINGS")) if hud.menu_center else ""
	if hud.menu_items.is_empty():
		return
	hud.menu_index = clampi(hud.menu_index, 0, hud.menu_items.size() - 1)
	# 剛換選單時，滑鼠停的位置不該直接選到新選單的某一項。
	var m: Vector2 = main.mouse_window()
	if not main.key_mode and m != _mouse:
		_mouse = m
		for k in hud.menu_rects.size():
			if (hud.menu_rects[k].row as Rect2).has_point(m):
				hud.menu_index = k


func _is_armed(id: String) -> bool:
	return _armed == id and Time.get_ticks_msec() / 1000.0 < _armed_until


func _arm(id: String) -> void:
	_armed = id
	_armed_until = Time.get_ticks_msec() / 1000.0 + 3.0


## 每個選單有哪些選項。value 是寫在右邊的字；slider 為 true 的可以左右調。
func _entries_for(menu: String) -> Array:
	match menu:
		"title":
			var list := []
			if _save_hour != "":
				list.append({"id": "continue", "label": T.t("CONTINUE"), "value": _save_hour})
			list.append({"id": "new", "label": T.t("PRESS AGAIN") if _is_armed("new") else T.t("NEW NIGHT"),
					"value": T.t("Overwrites save") if _is_armed("new") else ""})
			list.append({"id": "settings", "label": T.t("SETTINGS")})
			return list
		"pause":
			var saved := ""
			if main.state != null and main.state.round_no > 0 and main.phase in ["place", "pick"]:
				saved = T.t("Saved at %s") % main.state.hour()
			# 演出到一半停住時，只能繼續或調設定：重開和回主畫面要等演出播完，
			# 不然停住的演出之後還會接著跑，動到已經換掉的這一晚。
			if main.busy:
				return [
					{"id": "resume", "label": T.t("RESUME")},
					{"id": "settings", "label": T.t("SETTINGS")},
				]
			return [
				{"id": "resume", "label": T.t("RESUME")},
				{"id": "settings", "label": T.t("SETTINGS")},
				{"id": "restart", "label": T.t("PRESS AGAIN") if _is_armed("restart") else T.t("RESTART NIGHT")},
				{"id": "quit", "label": T.t("TITLE SCREEN"), "value": saved},
			]
		"settings":
			return [
				{"id": "volume", "label": T.t("VOLUME"), "value": str(T.get_value("volume", SaveStore.VOLUME_DEFAULT)), "slider": true},
				{"id": "brightness", "label": T.t("BRIGHTNESS"), "value": str(T.get_value("brightness", SaveStore.BRIGHT_DEFAULT)), "slider": true},
				{"id": "language", "label": T.t("LANGUAGE"), "value": "English" if T.lang == "en" else "繁體中文"},
				{"id": "tutorial", "label": T.t("REPLAY TUTORIAL"), "value": T.t("Done") if _tutorial_reset else ""},
				{"id": "back", "label": T.t("BACK")},
			]
	return []


## 鍵盤、手把在選單裡：上下選、A 確定、左右調數值、B 返回。
func action(act: String) -> void:
	if locked:
		return
	var items := _entries_for(which)
	if items.is_empty():
		return
	var hud = main.hud
	main.key_mode = true
	hud.menu_index = clampi(hud.menu_index, 0, items.size() - 1)
	var id: String = items[hud.menu_index].id
	match act:
		"up":
			hud.menu_index = posmod(hud.menu_index - 1, items.size())
			main.audio.play("ui", 1.1, -6.0)
		"down":
			hud.menu_index = posmod(hud.menu_index + 1, items.size())
			main.audio.play("ui", 1.1, -6.0)
		"left", "prev":
			_adjust(id, -1)
		"right", "next":
			_adjust(id, 1)
		"use", "ignite":
			_pick(id)
		"cancel", "escape", "pause":
			back()


## 滑鼠、手指點選單：點到哪一項就選哪一項；滑桿點左右兩格調整。暫停時點選單外面等於返回。
func click() -> void:
	if locked:
		return
	var hud = main.hud
	var m: Vector2 = main.mouse_window()
	var items := _entries_for(which)
	for k in mini(hud.menu_rects.size(), items.size()):
		var r: Dictionary = hud.menu_rects[k]
		var id: String = items[k].id
		if (r.minus as Rect2).has_point(m):
			hud.menu_index = k
			_adjust(id, -1)
			return
		if (r.plus as Rect2).has_point(m):
			hud.menu_index = k
			_adjust(id, 1)
			return
		if (r.row as Rect2).has_point(m):
			hud.menu_index = k
			_pick(id)
			return
	if hud.menu_center:
		back()


func back() -> void:
	if which == "settings":
		main.audio.play("ui")
		open(_from if _from != "" else "title")
	elif which == "pause":
		main.audio.play("ui")
		close()


## 音量、亮度、語言：往左或往右調一格。
func _adjust(id: String, step: int) -> void:
	match id:
		"volume", "brightness":
			SaveStore.adjust(id, step)
		"language":
			main.toggle_language()
			return
		_:
			return
	SaveStore.apply_settings(main.brightness_mat)
	main.audio.play("ui")


func _pick(id: String) -> void:
	match id:
		"continue":
			main.audio.play("ui")
			main.continue_run()
		"new":
			# 有存檔時要按兩次，免得不小心蓋掉
			if _save_hour != "" and not _is_armed("new"):
				_arm("new")
				main.audio.play("ui")
				return
			main.audio.play("ui")
			main.start_run(true)
		"settings":
			main.audio.play("ui")
			_from = which
			open("settings")
		"back":
			back()
		"resume":
			main.audio.play("ui")
			close()
		"restart":
			if not _is_armed("restart"):
				_arm("restart")
				main.audio.play("ui")
				return
			main.start_run(false)
		"quit":
			main.audio.play("ui")
			close()
			main.enter_title()
		"language":
			main.toggle_language()
		"tutorial":
			main.reset_tutorial()
			_tutorial_reset = true
		"volume", "brightness":
			SaveStore.adjust(id, 1, true)
			SaveStore.apply_settings(main.brightness_mat)
			main.audio.play("ui")
