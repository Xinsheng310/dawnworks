extends RefCounted
## 存檔與玩家設定：這一晚的進度、最好成績、音量與亮度。不碰場景。
##
## 這一晚的進度：每個小時開始時寫一次（user://dawnworks_run.cfg），天亮或失敗後刪掉。
## 最好成績、音量、亮度存在 texts.gd 的設定檔裡（T.get_value / T.set_value）。
## 測試、模擬、示範時 T.save_enabled 是 false，這裡什麼都不寫。

const T = preload("res://scripts/texts.gd")
const RunState = preload("res://scripts/run_state.gd")

const RUN_SAVE := "user://dawnworks_run.cfg"
const VOLUME_MAX := 10
const VOLUME_DEFAULT := 8
const BRIGHT_MAX := 9
const BRIGHT_DEFAULT := 5


static func write_run(state: RunState) -> void:
	if not T.save_enabled or state == null:
		return
	var config := ConfigFile.new()
	config.set_value("run", "data", state.to_save())
	config.save(RUN_SAVE)


static func read_run() -> Dictionary:
	if not FileAccess.file_exists(RUN_SAVE):
		return {}
	var config := ConfigFile.new()
	if config.load(RUN_SAVE) != OK:
		return {}
	var data = config.get_value("run", "data", {})
	return data if data is Dictionary else {}


static func clear_run() -> void:
	if T.save_enabled and FileAccess.file_exists(RUN_SAVE):
		var dir := DirAccess.open("user://")
		if dir != null:
			dir.remove(RUN_SAVE.get_file())


## 存檔停在幾點（主畫面「繼續」旁邊顯示）。沒有存檔時是空字串。
static func saved_hour() -> String:
	var data := read_run()
	if data.has("round_no") and int(data.round_no) >= 1 and int(data.round_no) <= RunState.ROUNDS:
		return RunState.HOURS[int(data.round_no) - 1]
	return ""


## 一晚結束：更新最好成績（撐到第幾個小時、看過幾次天亮）。
## 記錄這一晚的結果。回傳 true 表示整晚總分破了紀錄。
static func record(round_no: int, won: bool, night_total: int) -> bool:
	T.set_value("best_round", maxi(T.get_value("best_round", 0), round_no + (1 if won else 0)))
	if won:
		T.set_value("dawns", T.get_value("dawns", 0) + 1)
	var beat := night_total > best_score()
	if beat:
		T.set_value("best_score", night_total)
	return beat


## 歷史最高的整晚總分（還沒玩過是 0）。
static func best_score() -> int:
	return int(T.get_value("best_score", 0))


## 主畫面下方顯示的最好成績。
static func records_text() -> String:
	var best := T.get_value("best_round", 0)
	if best <= 0:
		return ""
	var text := T.t("Best score: %d") % best_score() + "      "
	text += T.t("Furthest: %s") % ("06:00" if best > RunState.ROUNDS else RunState.HOURS[best - 1])
	var dawns := T.get_value("dawns", 0)
	if dawns > 0:
		text += "      " + T.t("Dawns seen: %d") % dawns
	return text


## 音量和亮度套到遊戲裡。brightness 是蓋在整個畫面上的 shader。
static func apply_settings(brightness: ShaderMaterial) -> void:
	var volume := T.get_value("volume", VOLUME_DEFAULT)
	# 好幾個音效疊在一起時會爆音，預設的音量（8）是 -6 dB。
	AudioServer.set_bus_mute(0, volume <= 0)
	AudioServer.set_bus_volume_db(0, -6.0 + linear_to_db(maxf(1.0, float(volume)) / float(VOLUME_DEFAULT)))
	brightness.set_shader_parameter("gamma", 1.0 + 0.09 * float(T.get_value("brightness", BRIGHT_DEFAULT) - BRIGHT_DEFAULT))


## 音量或亮度往左、往右調一格。wrap 為 true 時超過上限會繞回最小（點選項本身時用）。
static func adjust(id: String, step: int, wrap := false) -> void:
	match id:
		"volume":
			var v := T.get_value("volume", VOLUME_DEFAULT) + step
			T.set_value("volume", (0 if v > VOLUME_MAX else v) if wrap else clampi(v, 0, VOLUME_MAX))
		"brightness":
			var b := T.get_value("brightness", BRIGHT_DEFAULT) + step
			T.set_value("brightness", (1 if b > BRIGHT_MAX else b) if wrap else clampi(b, 1, BRIGHT_MAX))
