extends RefCounted
## 遊戲裡的文字與語言切換。程式裡一律寫英文原文，要顯示時用 t() 包起來；
## 語言是繁體中文時，t() 會查下面的對照表換成中文，查不到就維持英文。
## 要加新的句子：在程式裡用 T.t("English text")，再到 ZH 補上對應的中文。
##
## 說明要短：下方黑邊用大字一行寫完，英文大約 60 個字母、中文大約 30 個字以內。
## 零件的分類（齒輪、鈴、不滑動、會傳動…）用標籤表示，說明裡不用再重複。

const SETTINGS_PATH := "user://clock_shift.cfg"     # 舊名稱留著，才讀得到已經存過的語言設定

static var lang := "en"        # "en" 或 "zh"；預設英文
static var flags := {}         # 記住的事（例如教學的哪些步驟已經教過），和語言存在同一個設定檔
static var save_enabled := true   # 自動測試、示範時不寫設定檔
static var values := {}        # 設定（音量、亮度）和最好成績，也存在同一個設定檔

const ZH := {
	# ---- 介面 ----
	"TARGET %d / SCORE %d": "目標 %d ／ 分數 %d",
	"PICK %d": "挑 %d 個",
	"TAKE THESE %d": "帶走這 %d 個",
	"FELL OFF": "掉下來的",
	"Tap a part to read it. Take %d to your desk.": "點零件看說明。挑 %d 個帶到桌上。",
	"You can only take %d.": "只能帶 %d 個。",
	"THE CLOCK STOPPED AT %s": "鐘停在 %s",
	"Score %d, target %d.  Click to try another night.": "分數 %d，目標 %d。點擊再試一晚。",
	"Dawn. The clock runs again.": "天亮了，鐘重新走動。",
	"THANK YOU FOR PLAYING": "感謝遊玩",
	"Enjoyed it? Follow SailSnail Games on itch.io for our next game.": "喜歡的話，在 itch.io 追蹤 SailSnail Games，下一款遊戲出來就會通知你。",
	"Made for GitHub Game Off 2026.  Click to work another night.": "GitHub Game Off 2026 參賽作品。點擊再值一晚。",
	"NEXT HOUR: %s": "下個小時：%s",
	"AFTER THE SHIFT": "滑動之後",
	"The panel as it will be when power flows.": "通電時面板會是這個樣子。",
	"IGNITE?": "點火？",
	"IGNITE": "點火",
	"PRESS AGAIN": "再按一次",
	"PICKED %d / %d": "已選 %d ／ %d",
	# ---- 選單 ----
	"Every hour, the machine shifts.": "每過一個小時，機器就變一次。",
	"MENU": "選單",
	"CONTINUE": "繼續",
	"NEW NIGHT": "新的一晚",
	"Overwrites save": "會蓋掉存檔",
	"SETTINGS": "設定",
	"PAUSED": "暫停",
	"LOADING": "載入中",
	"RESUME": "繼續",
	"RESTART NIGHT": "重開這一晚",
	"TITLE SCREEN": "回主畫面",
	"Saved at %s": "存在 %s",
	"VOLUME": "音量",
	"BRIGHTNESS": "亮度",
	"LANGUAGE": "語言",
	"REPLAY TUTORIAL": "重看教學",
	"Done": "已重設",
	"BACK": "返回",
	"Back": "返回",
	"BEST": "最好成績",
	"Best score: %d": "最高分 %d",
	"NIGHT TOTAL": "整晚總分",
	"NEW BEST SCORE": "新的最高分！",
	"%d points tonight.  Best: %d": "今晚 %d 分。最高分：%d",
	"Furthest: %s": "最遠撐到 %s",
	"Dawns seen: %d": "看過天亮 %d 次",
	"The saved night could not be read.": "存檔讀不出來，已經清掉。",
	# ---- 開局引導 ----
	"Hang a GEAR by the boiler.": "把齒輪掛到鍋爐旁邊那一格",
	"Add a gear next to it.": "再接一個齒輪，它會被帶動",
	"Press IGNITE to score.": "按「點火」，接到動力的才得分",
	"Hang the rest too. Parts stay.": "剩下的也掛上去，零件會一直留著",
	"PARTS STAY": "零件會留著",
	"Hung parts stay on the panel and score again every hour. Use as many desk parts as you can.": "掛上去的零件會一直留在面板上，之後每個小時點火都會再得分。桌上的零件盡量都用上。",
	"Pick 3. Point to read each.": "挑 3 個帶走，指著可看說明",
	"Rows slide! Try PREVIEW.": "箭頭那排會先滑動，按預覽看看",
	"HOLDING: %s": "拿著：%s",
	"Pick up": "拿起",
	"Put down": "放下",
	"Cancel": "取消",
	"Switch": "換零件",
	"Select": "選取",
	"Take": "帶走",
	"Pick %d parts first.": "要先選滿 %d 個。",
	"Press again to ignite. One ignition per hour.": "再按一次就點火。每個小時只能點一次。",
	"NOT ALLOWED": "不行",
	"BOILER": "鍋爐",
	"Press IGNITE. The panel shifts, then power flows.": "按「點火」。面板先滑動，再通電。",
	"Take a part from the desk and hang it next to the boiler.": "從桌上拿零件，掛到鍋爐旁邊那一格。",
	"Press IGNITE when ready. Reach the target score.": "準備好就按「點火」。分數要到達目標。",
	"On ignition the arrow's row slides one socket, THEN power flows. A lit lamp means that part will be powered.":
		"點火時，箭頭那一排先滑一格，然後才通電。格子上的燈亮著，表示那個零件會通電。",
	"PREVIEW SHIFT": "預覽滑動",
	"BACK TO NOW": "回到現在",
	"Pick that part up first.": "先把那個零件拿起來。",
	"OIL LEAK: use an empty socket.": "漏油：只能放空格。",
	"That socket cannot be used this hour.": "這一格這個小時不能用。",
	"Old parts stay. Hang a new part over one to replace it.": "舊零件拆不掉。蓋上新零件就能替換。",
	# ---- 分類標籤 ----
	"PASSES POWER": "會傳動",
	"NO PASS": "不傳動",
	"BLOCKS": "擋路",
	"FIXED": "不滑動",
	"GROWS": "會成長",
	# ---- 零件 ----
	"GEAR": "齒輪",
	"+1.": "+1。",
	"+3.": "+3。",
	"SHAFT": "傳動軸",
	"No points. Passes power left and right.": "不得分。只往左右傳動。",
	"No points. Passes power up and down.": "不得分。只往上下傳動。",
	"SCRAP": "廢鐵",
	"Cover it with a new part to throw it away.": "蓋上新零件就能丟掉它。",
	"CHAIN GEAR": "鏈齒輪",
	"+1 per GEAR triggered before it.": "前面每觸發一個「齒輪」+1。",
	"FLYWHEEL": "飛輪",
	"+1 per 2 parts triggered before it.": "前面每觸發 2 個零件 +1。",
	"WORN GEAR": "磨合齒輪",
	"+%d. Each trigger adds +1 forever.": "+%d。每次觸發後永久再 +1。",
	"BELL": "鈴",
	"+4 per BELL in its row and column.": "同排同列每個「鈴」+4。",
	"TUNING FORK": "音叉",
	"+3 each time a neighbour triggers.": "相鄰零件每觸發一次 +3。",
	"CHIME": "編鐘",
	"Rings each BELL in its row again.": "讓同排的「鈴」再觸發一次。",
	"ANCHOR": "錨",
	"RIVET": "鉚釘",
	"+%d. Each shift it sits out adds +1 forever.": "+%d。每次滑動沒被帶走，永久再 +1。",
	"VISE": "虎鉗",
	"Its whole row never shifts.": "它那一整排都不會滑動。",
	"SLIDER": "滑塊",
	"+%d. Each time it shifts adds +3 forever.": "+%d。每被滑動一次，永久再 +3。",
	"SPRING": "彈簧",
	"+2. Pushed off the panel: +5, back to desk.": "+2。被推出面板：+5，並回到桌上。",
	"ROLLER": "滾輪",
	"+2. When shifted, triggers its neighbours.": "+2。被滑動時觸發相鄰零件。",
	# ---- 變體 ----
	"BRASS": "黃銅",
	"+1 per trigger.": "每次觸發 +1。",
	"POLISHED": "拋光",
	"Triggers twice.": "觸發兩次。",
	"MAGNETIC": "磁化",
	"Never shifts.": "不會滑動。",
	"TUNED": "調音",
	"Counts as a BELL.": "算一個「鈴」。",
	"%s %s": "%s%s",                 # 變體加零件名稱，例如 BRASS BELL → 黃銅鈴
	"%s  %s": "%s　%s",              # 零件說明加變體說明
	# ---- 故障 ----
	"LOW PRESSURE": "鍋爐降壓",
	"Power reaches only 6 parts deep.": "動力最多只傳 6 格。",
	"DAMP BELLS": "鐘聲受潮",
	"Each BELL counts only itself.": "每個「鈴」只算自己。",
	"PENDULUM SWING": "擺錘撞擊",
	"Two more rows shift.": "多滑動兩排。",
	"RUST CREEP": "鏽蝕蔓延",
	"Two parts seize up, like scrap.": "兩個零件鏽死，像廢鐵。",
	"OIL LEAK": "漏油",
	"No replacing old parts. Empty sockets only.": "不能替換舊零件，只能放空格。",
	"BOILER SHIFT": "鍋爐換位",
	"The boiler feeds the next row over.": "鍋爐改接隔壁那一排。",
	"BLACKOUT": "停電",
	"Lamps are out: no power lamps, no preview.": "燈熄了：沒有通電燈號，也不能預覽。",
	"JAMMED": "齒輪卡死",
	"The centre socket cannot be used.": "正中間那格不能用。",
}


## 把英文原文換成目前語言的文字。
static func t(text: String) -> String:
	if lang == "zh" and ZH.has(text):
		return ZH[text]
	return text


static func toggle() -> void:
	lang = "zh" if lang == "en" else "en"
	_save()


static func get_flag(key: String) -> bool:
	return bool(flags.get(key, false))


static func set_flag(key: String, on := true) -> void:
	if get_flag(key) == on:
		return
	flags[key] = on
	_save()


static func get_value(key: String, default_value: int) -> int:
	return int(values.get(key, default_value))


static func set_value(key: String, value: int) -> void:
	if values.has(key) and int(values[key]) == value:
		return
	values[key] = value
	_save()


## 把語言和記住的事一起寫進設定檔（整份重寫，所以兩樣都要寫）。
static func _save() -> void:
	if not save_enabled:
		return
	var config := ConfigFile.new()
	config.set_value("settings", "lang", lang)
	for key in flags:
		config.set_value("flags", key, flags[key])
	for key in values:
		config.set_value("values", key, values[key])
	config.save(SETTINGS_PATH)


## 讀回上次選的語言。沒有紀錄時，系統語言是中文就用中文。
static func load_settings() -> void:
	var config := ConfigFile.new()
	if config.load(SETTINGS_PATH) == OK:
		lang = str(config.get_value("settings", "lang", "en"))
		if config.has_section("flags"):
			for key in config.get_section_keys("flags"):
				flags[key] = config.get_value("flags", key)
		if config.has_section("values"):
			for key in config.get_section_keys("values"):
				values[key] = config.get_value("values", key)
	# 沒有存過設定（第一次玩）一律用英文，不看瀏覽器的語言；中文在「設定 → 語言」切換
	if lang != "zh":
		lang = "en"
