extends Node
## 驗收工具。正式遊玩時什麼都不做。
##   --autotest        檢查規則，並讓自動玩家跑完整班（搭配 --headless）
##   --sim <局數>       平衡模擬：每個流派各跑這麼多局，印出過關率與每回合分數
##   --shot <資料夾>    輸出幾張固定畫面的截圖（要開視窗）
##   --demo <流派>      展示：自動玩家用正常速度玩一整班（搭配 --write-movie 錄影）
##   --seed <數字>      固定亂數

const Parts = preload("res://scripts/parts.gd")
const Board = preload("res://scripts/board.gd")
const RunState = preload("res://scripts/run_state.gd")
const Bot = preload("res://scripts/bot.gd")
const T = preload("res://scripts/texts.gd")

const STYLES := ["chain", "bells", "lock", "flow", "mixed", "basic", "random"]

var main: Node
var _fails := 0
var _passes := 0


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.has("--autotest"):
		_autotest.call_deferred()
	var i := args.find("--sim")
	if i >= 0 and i + 1 < args.size():
		_sim.call_deferred(int(args[i + 1]))
	i = args.find("--demo")
	if i >= 0 and main.has_method("debug_demo"):
		main.debug_demo.call_deferred(args[i + 1] if i + 1 < args.size() and not args[i + 1].begins_with("--") else "chain")
	i = args.find("--shot")
	if i >= 0 and i + 1 < args.size() and main.has_method("debug_shots"):
		main.debug_shots.call_deferred(args[i + 1])


func _check(ok: bool, what: String) -> void:
	if ok:
		_passes += 1
		print("[test] PASS  ", what)
	else:
		_fails += 1
		print("[test] FAIL  ", what)


## 用一張文字地圖建盤面，寫測試比較好讀。每列 5 個代號，用空白分開：
##   .  空格      G 齒輪    H 橫軸    V 直軸    X 廢鐵    C 鏈齒輪  F 飛輪   W 磨合齒輪
##   B 鈴        T 音叉    M 編鐘    A 錨      R 鉚釘    Z 虎鉗    S 滑塊   P 彈簧   O 滾輪
## 代號後面可以加變體：b 黃銅、p 拋光、m 磁化、t 調音（例如 Gp）。
const CODES := {"G": "gear", "H": "shaft_h", "V": "shaft_v", "X": "scrap", "C": "chain_gear", "F": "flywheel",
		"W": "worn_gear", "B": "bell", "T": "tuning_fork", "M": "chime", "A": "anchor", "R": "rivet",
		"Z": "vise", "S": "slider", "P": "spring", "O": "roller"}
const VARIANT_CODES := {"b": "brass", "p": "polished", "m": "magnet", "t": "tuned"}


func _board(rows: Array) -> Board:
	var board := Board.new()
	for r in rows.size():
		var tokens: PackedStringArray = str(rows[r]).split(" ", false)
		for c in tokens.size():
			var token := tokens[c]
			if token == ".":
				continue
			var variant := ""
			if token.length() > 1:
				variant = VARIANT_CODES[token.substr(1, 1)]
			board.cells[Board.idx(r, c)] = Parts.make(CODES[token.substr(0, 1)], variant)
	return board


func _total(rows: Array) -> int:
	return int(_board(rows).ignite(false).total)


func _autotest() -> void:
	# 分數照 parts.gd 的數值算，調平衡時不用改測試。
	var g := Parts.GEAR_VALUE
	var bell := Parts.BELL_VALUE
	# ---- 傳動 ----
	_check(_total([". . . . .", ". . . . .", "G . . . .", ". . . . .", ". . . . ."]) == g, "鍋爐前的齒輪會轉")
	_check(_total([". . . . .", ". . . . .", ". G . . .", ". . . . .", ". . . . ."]) == 0, "沒接到鍋爐的齒輪不得分")
	_check(_total([". . . . .", ". . . . .", "G G G . .", ". . . . .", ". . . . ."]) == 3 * g, "三顆齒輪相連，三顆都得分")
	_check(_total([". . . . .", ". G . . .", "G . . . .", ". . . . .", ". . . . ."]) == g, "斜角不會傳動")
	_check(_total(["G . . . .", "G . . . .", "G . . . .", "G . . . .", "G . . . ."]) == 5 * g, "上下也會傳動")
	_check(_total([". . . . .", ". . . . .", "G H G . .", ". . . . .", ". . . . ."]) == 2 * g, "橫軸左右傳動")
	_check(_total([". . . . .", ". . . . .", "G V G . .", ". . . . .", ". . . . ."]) == g, "直軸不接左右")
	_check(_total(["G . . . .", "V . . . .", "G . . . .", ". . . . .", ". . . . ."]) == 2 * g, "直軸上下傳動")
	_check(_total([". . . . .", ". . . . .", "V . . . .", ". . . . .", ". . . . ."]) == 0, "鍋爐前放直軸接不上")
	_check(_total([". . . . .", ". . . . .", "G X G . .", ". . . . .", ". . . . ."]) == g, "廢鐵會擋住動力")
	_check(_total([". . . . .", ". . . . .", "G B G . .", ". . . . .", ". . . . ."]) == g + bell, "鈴不往外傳動（後面的齒輪沒接上）")
	var order_board := _board([". . . . .", "G . . . .", "G G . . .", ". . . . .", ". . . . ."])
	var order_events: Array = order_board.ignite(false).events
	_check(int(order_events[0].cell) == Board.idx(2, 0) and order_events.size() == 3, "離鍋爐最近的先觸發")

	# ---- 長鏈 ----
	_check(_total([". . . . .", ". . . . .", "G G C . .", ". . . . .", ". . . . ."]) == 2 * g + 2, "鏈齒輪 = 前面的齒輪數")
	_check(_total([". . . . .", ". . . . .", "G G G G C", ". . . . .", ". . . . ."]) == 4 * g + 4, "路越長鏈齒輪越值錢")
	_check(_total([". . . . .", ". . . . .", "G H F G .", ". . . . .", ". . . . ."]) == g + int(2.0 / Parts.FLYWHEEL_PER), "飛輪 = 前面觸發的零件數 / %d，而且不往外傳" % Parts.FLYWHEEL_PER)
	var worn := _board([". . . . .", ". . . . .", "W . . . .", ". . . . .", ". . . . ."])
	var w0 := int(worn.ignite(false).total)
	var w1 := int(worn.ignite(true).total)
	var w2 := int(worn.ignite(true).total)
	_check(w0 == 1 and w1 == 1 and w2 == 2, "磨合齒輪每觸發一次永久 +1；試算不會讓它成長")

	# ---- 共鳴 ----
	_check(_total([". . . . .", "B B B . .", "G G G . .", ". . . . .", ". . . . ."]) == 3 * g + 9 * bell, "三個鈴同一排，每個算 3 個鈴")
	_check(_total(["B . . . .", ". B . . .", "G G . . .", ". . . . .", ". . . . ."]) == 2 * g + bell, "不同排不同列的鈴各算各的（只有一個接上）")
	var damp := _board([". . . . .", "B B B . .", "G G G . .", ". . . . .", ". . . . ."])
	damp.damp_bells = true
	_check(int(damp.ignite(false).total) == 3 * g + 3 * bell, "鐘聲受潮：鈴只算自己")
	_check(_total([". . . . .", "T . . . .", "G . . . .", ". . . . .", ". . . . ."]) == g + Parts.FORK_VALUE, "音叉：相鄰零件觸發時 +%d" % Parts.FORK_VALUE)
	_check(_total([". . . . .", "B M . . .", "G G . . .", ". . . . .", ". . . . ."]) == 2 * g + 2 * bell, "編鐘讓同一排的鈴再響一次")
	_check(_total([". . . . .", "B . . . .", "Gt . . . .", ". . . . .", ". . . . ."]) == g + 2 * bell, "調音的齒輪也算一個鈴")

	# ---- 變體 ----
	_check(_total([". . . . .", ". . . . .", "Gp . . . .", ". . . . .", ". . . . ."]) == 2 * g, "拋光：觸發兩次")
	_check(_total([". . . . .", ". . . . .", "Gb . . . .", ". . . . .", ". . . . ."]) == g + Parts.BRASS_BONUS, "黃銅：多 +%d" % Parts.BRASS_BONUS)

	# ---- 盤面 Shift ----
	var s1 := _board([". . . . .", ". . . . .", "G G . . G", ". . . . .", ". . . . ."])
	var r1: Dictionary = s1.shift("row", 2, 1)
	_check(s1.cells[Board.idx(2, 0)] == null and s1.cells[Board.idx(2, 1)] != null and s1.cells[Board.idx(2, 2)] != null
			and r1.fell.size() == 1, "往右推一格，最右邊的掉出去")
	var s2 := _board([". . . . .", ". . . . .", "G G A . .", ". . . . .", ". . . . ."])
	var r2: Dictionary = s2.shift("row", 2, 1)
	_check(r2.moves.is_empty() and s2.cells[Board.idx(2, 0)] != null, "錨不會動，後面的也被擋住")
	var s3 := _board([". . . . .", ". . . . .", "G . Z . G", ". . . . .", ". . . . ."])
	_check(s3.shift("row", 2, 1).blocked, "虎鉗那一排整排不動")
	var s4 := _board([". . G . .", ". . . . .", ". . Z . .", ". . . . .", ". . . . ."])
	s4.shift("col", 2, 1)
	_check(s4.cells[Board.idx(1, 2)] != null and s4.cells[Board.idx(2, 2)].id == "vise", "虎鉗在直列裡只是不會動")
	var s5 := _board([". . . . .", ". . . . .", "S . . . P", ". . . . .", ". . . . ."])
	var r5: Dictionary = s5.shift("row", 2, 1)
	_check(int(s5.cells[Board.idx(2, 1)].perm) == 1 + Parts.SLIDER_GROWTH, "滑塊被推一次永久 +%d" % Parts.SLIDER_GROWTH)
	_check(int(r5.bank) == 5 and r5.fell[0].id == "spring", "彈簧被推出盤外 +5")
	var s6 := _board([". G . . .", "O . . . .", ". . . . .", ". . . . .", ". . . . ."])
	var r6: Dictionary = s6.shift("row", 1, 1)
	_check(int(r6.bank) == g, "滾輪被推動，相鄰的齒輪觸發一次")
	var s7 := _board([". . . . .", ". . . . .", "Gm . . . .", ". . . . .", ". . . . ."])
	s7.shift("row", 2, 1)
	_check(s7.cells[Board.idx(2, 0)] != null, "磁化的零件不會被推走")

	# ---- 故障的限制 ----
	var long := _board(["G G G G G", ". . . . G", "G G G G G", ". . . . .", ". . . . ."])
	_check(int(long.ignite(false).total) == 11 * g, "沒有限制時 11 顆齒輪都會轉")
	long.max_dist = 6
	_check(int(long.ignite(false).total) == 6 * g, "鍋爐降壓：動力只傳 6 格")
	var jam := _board([". . . . .", ". . . . .", "G G G G .", ". . . . .", ". . . . ."])
	jam.jam_center = true
	_check(int(jam.ignite(false).total) == 2 * g and not jam.can_place(Board.CENTER), "齒輪卡死：正中間那格斷掉")
	var rust := _board([". . . . .", ". . . . .", "G G G . .", ". . . . .", ". . . . ."])
	rust.rusted = [int(rust.cells[Board.idx(2, 1)].uid)]
	_check(int(rust.ignite(false).total) == g, "鏽蝕蔓延：被鏽蝕的零件當成廢鐵")

	# ---- 一班的流程 ----
	var state := RunState.new()
	state.start(11)
	state.begin_round()
	var gear_count := 0
	for part in state.hand:
		if part.id == "gear":
			gear_count += 1
	_check(state.hand.size() == RunState.FIRST_HAND and gear_count >= 2, "第一回合桌上有 %d 個零件，至少兩顆齒輪" % RunState.FIRST_HAND)
	var entry := Board.idx(2, 0)
	var gear_index := 0
	for k in state.hand.size():
		if state.hand[k].id == "gear":
			gear_index = k
			break
	_check(state.place(gear_index, entry) and state.can_take(entry), "這回合放的零件可以收回")
	state.take(entry)
	_check(state.hand.size() == RunState.FIRST_HAND and state.board.cells[entry] == null, "收回之後零件回到桌上")
	var scrap_cell := -1
	for k in state.board.cells.size():
		if state.board.cells[k] != null and state.board.cells[k].id == "scrap":
			scrap_cell = k
			break
	_check(not state.can_take(scrap_cell) and state.can_put(scrap_cell) == "replace", "之前留下的零件拆不下來，只能蓋上去替換")
	state.place(gear_index, scrap_cell)
	_check(state.board.cells[scrap_cell].id == "gear", "可以把新零件蓋在廢鐵上")
	state.take(scrap_cell)
	_check(state.board.cells[scrap_cell].id == "scrap", "把新零件收回來，被蓋掉的舊零件會回到原位")
	for k in state.hand.size():
		if state.hand[k].id == "gear":
			gear_index = k
			break
	state.place(gear_index, entry)
	var first: Dictionary = state.ignite()
	_check(int(first.score) == g and not first.passed and state.phase == "lost", "分數不到目標就結束")

	# 蓋掉舊的齒輪：舊齒輪回到袋子；收回時從袋子拿回來。
	var swap := RunState.new()
	swap.start(4)
	swap.begin_round()
	var old_gear := Parts.make("gear")
	swap.board.cells[Board.idx(2, 0)] = old_gear
	swap.place(0, Board.idx(2, 0))
	_check(not swap.hand.has(old_gear) and not swap.carry.has(old_gear) and swap.board.cells[Board.idx(2, 0)] != old_gear,
			"蓋掉舊零件：舊零件直接丟掉，不會回到桌上")
	swap.take(Board.idx(2, 0))
	_check(swap.board.cells[Board.idx(2, 0)] == old_gear, "收回新零件：被蓋掉的舊零件回到原位")
	swap.fault = "oil"
	_check(swap.can_put(Board.idx(2, 0)) == "" and swap.can_put(Board.idx(0, 4)) != "", "漏油：不能替換，只能放空格")

	# 點火時盤面先滑動，再通電。
	var slide := RunState.new()
	slide.start(6)
	slide.begin_round()
	for i in slide.board.cells.size():
		slide.board.cells[i] = null
	slide.board.cells[Board.idx(2, 1)] = Parts.make("gear")
	slide.board.cells[Board.idx(2, 2)] = Parts.make("gear")
	slide.shifts = [{"axis": "row", "index": 2, "dir": -1}]
	var look: Dictionary = slide.preview()
	_check(int(slide.board.ignite(false).total) == 0 and int(look.total) == 2 * g,
			"滑動前接不上（0 分），預覽算出滑動後會接上")
	var slid: Dictionary = slide.ignite()
	_check(int(slid.score) == 2 * g and slide.board.cells[Board.idx(2, 0)] != null, "點火時先滑動再通電：滑進來的齒輪接上了")

	var away := RunState.new()
	away.start(6)
	away.begin_round()
	for i in away.board.cells.size():
		away.board.cells[i] = null
	away.board.cells[Board.idx(2, 0)] = Parts.make("gear")
	away.board.cells[Board.idx(2, 4)] = Parts.make("spring")
	away.shifts = [{"axis": "row", "index": 2, "dir": 1}]
	var gone: Dictionary = away.ignite()
	var spring_back := false
	for part in away.carry:
		if part.id == "spring":
			spring_back = true
	_check(int(gone.score) == 5 and spring_back and away.fallen.is_empty(),
			"滑動把齒輪推離鍋爐（0 分），彈簧被推出去 +5 並直接回到桌上")

	var plan := RunState.new()
	plan.start(9)
	plan.begin_round()
	var toward_boiler := true
	for n in 200:
		for line in plan._plan_shifts(2):
			if line.axis == "row" and int(line.index) == plan.board.boiler_row and int(line.dir) != -1:
				toward_boiler = false
	_check(toward_boiler, "鍋爐那一排只會往鍋爐的方向滑（不然必定斷電）")

	var rivet_state := RunState.new()
	rivet_state.start(3)
	rivet_state.begin_round()
	rivet_state.board.cells[Board.idx(0, 0)] = Parts.make("rivet")
	rivet_state.shifts = [{"axis": "row", "index": 4, "dir": 1}]
	rivet_state.ignite()
	_check(int(rivet_state.board.cells[Board.idx(0, 0)].perm) == 2, "鉚釘沒被這次滑動帶走，永久 +1")

	var rusty := RunState.new()
	rusty.start(8)
	rusty.begin_round()
	for i in rusty.board.cells.size():
		rusty.board.cells[i] = null
	var rusted_gear := Parts.make("gear")
	rusty.board.cells[Board.idx(2, 1)] = rusted_gear
	rusty.board.cells[Board.idx(2, 2)] = Parts.make("gear")
	rusty.board.rusted = [int(rusted_gear.uid)]
	rusty.shifts = [{"axis": "row", "index": 2, "dir": -1}]
	_check(int(rusty.ignite().score) == 0, "鏽蝕跟著零件走：滑到鍋爐前面還是不會轉")

	# ---- 箱子：6 個挑 3 個 ----
	var crate := RunState.new()
	crate.start(5)
	crate.begin_round()
	for i in crate.board.cells.size():
		crate.board.cells[i] = null
	var kept := crate.hand.size()
	crate.board.cells[Board.idx(2, 0)] = Parts.make("gear")
	crate.board.cells[Board.idx(2, 1)] = Parts.make("gear")
	var grown := Parts.make("rivet")
	grown.perm = 6
	crate.board.cells[Board.idx(0, 4)] = grown
	crate.board.cells[Board.idx(1, 4)] = Parts.make("gear")
	crate.board.cells[Board.idx(3, 4)] = Parts.make("shaft_h")
	crate.shifts = [{"axis": "row", "index": 0, "dir": 1}, {"axis": "row", "index": 1, "dir": 1}, {"axis": "row", "index": 3, "dir": 1}]
	crate.ignite()
	var basics := 0
	var special_ids := {}
	var fell_count := 0
	var has_grown := false
	for part in crate.offers:
		if part.get("fell", false):
			fell_count += 1
			if part == grown:
				has_grown = true
		elif Parts.build(part) == "basic":
			basics += 1
		else:
			special_ids[part.id] = true
	_check(crate.phase == "pick" and crate.offers.size() == RunState.CRATE and crate.picks_needed() == RunState.PICKS,
			"過關後箱子裡有 %d 個零件，要挑 %d 個" % [RunState.CRATE, RunState.PICKS])
	_check(fell_count == RunState.CRATE_FALLEN and has_grown,
			"掉下去三個零件，箱子裡只放回 %d 個，成長過的鉚釘優先（+%d 保留）" % [RunState.CRATE_FALLEN, int(grown.perm)])
	_check(basics >= RunState.CRATE_BASICS and special_ids.size() == RunState.CRATE - fell_count - basics,
			"箱子裡至少有 %d 個基本零件，特殊零件不重複" % RunState.CRATE_BASICS)
	_check(not crate.choose([0, 1]) and not crate.choose([0, 0, 1]) and not crate.choose([0, 1, 9]),
			"挑的數量不對、重複、超出範圍都不行")
	var first_offer: Dictionary = crate.offers[0]
	_check(crate.choose([0, 1, 2]) and crate.carry.has(first_offer) and crate.carry.size() == kept + 3,
			"挑走的 3 個和桌上沒用到的零件，下個小時都在桌上")
	crate.begin_round()
	_check(crate.hand.size() == kept + 3 and crate.fallen.is_empty(), "下個小時桌上是上次沒用到的加上挑的 3 個；沒挑回來的就沒了")
	crate.fault = "oil"
	crate.fallen = []
	crate._make_offers()
	var specials_have_variant := true
	for part in crate.offers:
		if Parts.build(part) != "basic" and part.variant == "":
			specials_have_variant = false
	_check(specials_have_variant, "故障回合之後，箱子裡的特殊零件都帶變體")

	# ---- 繁體中文 ----
	var untranslated := []
	for id in Parts.DEFS:
		for key in ["name", "desc"]:
			if not T.ZH.has(str(Parts.DEFS[id][key])):
				untranslated.append(str(Parts.DEFS[id][key]))
	for id in Parts.VARIANTS:
		for key in ["name", "desc"]:
			if not T.ZH.has(str(Parts.VARIANTS[id][key])):
				untranslated.append(str(Parts.VARIANTS[id][key]))
	for id in RunState.FAULTS:
		for key in ["name", "desc"]:
			if not T.ZH.has(str(RunState.FAULTS[id][key])):
				untranslated.append(str(RunState.FAULTS[id][key]))
	_check(untranslated.is_empty(), "零件、變體、故障的名稱和說明都有中文（缺 %d 句：%s）" % [untranslated.size(), str(untranslated.slice(0, 3))])
	var font: Font = load("res://assets/fonts/cubic_11.ttf")
	var missing := {}
	for en in T.ZH:
		for text in [str(en), str(T.ZH[en])]:
			for k in text.length():
				var code: int = text.unicode_at(k)
				if code > 32 and not font.has_char(code):
					missing[text.substr(k, 1)] = true
	_check(missing.is_empty(), "字型有全部用到的字（缺 %d 個：%s）" % [missing.size(), "".join(missing.keys())])
	var format_ok := true
	for en in T.ZH:
		if str(en).count("%d") != str(T.ZH[en]).count("%d") or str(en).count("%s") != str(T.ZH[en]).count("%s"):
			format_ok = false
			print("[test] 格式不一致：", en)
	_check(format_ok, "中文句子裡的 %d、%s 數量和英文一樣")
	var before_lang := T.lang
	T.lang = "zh"
	var zh_title := Parts.title(Parts.make("bell", "brass"))
	var zh_desc := Parts.describe(Parts.make("rivet", "tuned"))
	T.lang = "en"
	var en_title := Parts.title(Parts.make("bell", "brass"))
	T.lang = before_lang
	_check(zh_title == "黃銅鈴" and en_title == "BRASS BELL" and zh_desc.contains("+1") and zh_desc.contains("算一個"),
			"切換語言：%s／%s，說明「%s」" % [en_title, zh_title, zh_desc])
	# 排版：每個零件（含每種變體）在兩種語言下，名稱加標籤要放得進一行、說明要能用大字一行寫完、
	# 吊牌上的說明不能超過四行。
	var Hud = load("res://scripts/hud.gd")
	var probe = Hud.new()
	probe.font = font
	var too_wide := []
	for language in ["en", "zh"]:
		T.lang = language
		for id in Parts.DEFS:
			for variant in ["", "brass", "polished", "magnet", "tuned"]:
				var part := Parts.make(id, variant)
				part.perm = 12
				var tag_list := []
				for tag in Parts.tags(part):
					tag_list.append(T.t(tag))
				var title_w: float = probe.text_width(Parts.title(part), 33) + 18.0 + probe.tags_width(tag_list)
				var desc_w: float = probe.text_width(Parts.describe(part), 33)
				var card: Vector2 = font.get_multiline_string_size(Parts.describe(part), HORIZONTAL_ALIGNMENT_LEFT, Hud.TAG_W - 24.0, 22)
				var name_w: float = probe.text_width(Parts.title(part), 22)
				if title_w > Hud.W - 40.0 or desc_w > Hud.W - 40.0 or card.y > 4.0 * 30.0 or name_w > Hud.TAG_W - 32.0:
					too_wide.append("%s %s %s（標題 %d、說明 %d、吊牌高 %d、吊牌名稱 %d）" % [language, id, variant, title_w, desc_w, card.y, name_w])
		for id in RunState.FAULTS:
			if probe.text_width(T.t(str(RunState.FAULTS[id].desc)), 33) > Hud.W - 40.0:
				too_wide.append("%s 故障 %s" % [language, id])
	T.lang = before_lang
	probe.free()
	for line in too_wide.slice(0, 8):
		print("[test] 放不下：", line)
	_check(too_wide.is_empty(), "所有零件、變體、故障的文字在兩種語言下都放得進版面（放不下的有 %d 個）" % too_wide.size())
	var tag_ok := Parts.tags(Parts.make("bell")).has("BELL") and Parts.tags(Parts.make("gear", "tuned")).has("BELL") \
			and Parts.tags(Parts.make("anchor")).has("FIXED") and Parts.tags(Parts.make("gear", "magnet")).has("FIXED") \
			and Parts.tags(Parts.make("chain_gear")).has("GEAR") and not Parts.tags(Parts.make("flywheel")).has("GEAR")
	_check(tag_ok, "分類標籤：鈴與調音零件有 BELL，錨與磁化零件有 FIXED，齒輪類有 GEAR")

	# ---- 自動玩家 ----
	var a: Dictionary = Bot.play_run(42, "chain")
	var b: Dictionary = Bot.play_run(42, "chain")
	_check(a.scores == b.scores, "同一個種子，結果完全一樣（分數 %s）" % str(a.scores))
	var wins := 0
	var runs := 0
	for style in ["chain", "bells", "lock", "flow"]:
		for seed_value in 30:
			runs += 1
			if Bot.play_run(seed_value + 100, style).won:
				wins += 1
	var rate := float(wins) / float(runs)
	_check(rate > 0.15 and rate < 0.85, "自動玩家四個流派各 30 局，通關率 %.0f%%（要在 15%%～85%% 之間）" % (rate * 100.0))

	# ---- 存檔 ----
	# 玩到第三個小時開頭存檔，經過文字（和寫進檔案一樣）讀回另一份；兩份用同樣的打法玩到底，結果要一模一樣。
	var live := RunState.new()
	live.start(77)
	live.begin_round()
	for n in 2:
		Bot.place_all(live)
		live.ignite()
		if live.phase != "pick":
			break
		live.choose(Bot.choose(live, "chain"))
		live.begin_round()
	var copy := RunState.new()
	var loaded := live.phase == "place" and copy.from_save(str_to_var(var_to_str(live.to_save())))
	var same := loaded and copy.round_no == live.round_no and copy.hand.size() == live.hand.size()
	var played := 0
	while same and live.phase == "place":
		Bot.place_all(live)
		Bot.place_all(copy)
		var ra: Dictionary = live.ignite()
		var rb: Dictionary = copy.ignite()
		played += 1
		same = int(ra.score) == int(rb.score) and live.phase == copy.phase
		if same and live.phase == "pick":
			live.choose(Bot.choose(live, "chain"))
			copy.choose(Bot.choose(copy, "chain"))
			live.begin_round()
			copy.begin_round()
			same = live.shifts == copy.shifts and live.fault == copy.fault
	_check(same and played > 0, "存檔讀回後接著玩 %d 個小時，分數、滑動、故障和沒存檔的一模一樣" % played)
	_check(not RunState.new().from_save({}) and not RunState.new().from_save({"version": 99}), "壞掉的存檔不會被讀進來")

	# ---- 場景 ----
	if main.has_method("debug_selftest"):
		var scene_ok: bool = await main.debug_selftest()
		_check(scene_ok, "場景內自動玩一整班，沒有程式錯誤")

	print("[test] 通過 %d 項，失敗 %d 項" % [_passes, _fails])
	get_tree().quit(1 if _fails > 0 else 0)


## 平衡模擬。先看每個流派照規則玩的通關率，再看「不管有沒有達標都玩完」時每回合拿幾分。
func _sim(count: int) -> void:
	print("[sim] 每個流派 %d 局。目標分數 %s" % [count, str(RunState.TARGETS)])
	print("[sim] 流派      通關率   平均過幾回合   各回合過關率（在還活著的局裡）")
	for style in STYLES:
		var wins := 0
		var reached_sum := 0
		var alive := []
		var passed := []
		alive.resize(RunState.ROUNDS)
		passed.resize(RunState.ROUNDS)
		alive.fill(0)
		passed.fill(0)
		for seed_value in count:
			var r: Dictionary = Bot.play_run(seed_value + 1000, style)
			wins += 1 if r.won else 0
			reached_sum += int(r.reached)
			for k in RunState.ROUNDS:
				if k <= int(r.reached):
					alive[k] += 1
				if k < int(r.reached):
					passed[k] += 1
		var per_round := ""
		for k in RunState.ROUNDS:
			per_round += " %3.0f%%" % (100.0 * passed[k] / maxf(1.0, alive[k]))
		print("[sim] %-8s  %5.1f%%   %5.2f        %s" % [style, 100.0 * wins / count, float(reached_sum) / count, per_round])
	print("[sim] 不看目標、玩完 8 回合時，每回合分數的 10%% / 25%% / 50%% / 75%% 位置：")
	for style in STYLES:
		var per := []
		for k in RunState.ROUNDS:
			per.append([])
		for seed_value in count:
			var r: Dictionary = Bot.play_run(seed_value + 1000, style, false)
			for k in r.scores.size():
				per[k].append(int(r.scores[k]))
		var line := ""
		for k in RunState.ROUNDS:
			var list: Array = per[k]
			list.sort()
			var n := list.size()
			@warning_ignore("integer_division")
			line += "  %d/%d/%d/%d" % [list[n / 10], list[n / 4], list[n / 2], list[n * 3 / 4]]
		print("[sim] %-8s %s" % [style, line])
	get_tree().quit()
