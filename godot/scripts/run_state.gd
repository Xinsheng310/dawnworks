extends RefCounted
## 一班的流程：零件袋、回合、目標分數、故障回合、選零件。純資料，不碰畫面。
##
## 一回合的順序：begin_round()（上一回合挑的零件放到桌上、預告這回合哪一排會滑動）→ place() / take()（擺放）
## → ignite()（盤面先照預告滑動，再通電計分）→ choose()（從箱子裡的 6 個挑 3 個）→ 下一回合的 begin_round()。
##
## 零件怎麼來：沒有零件袋，也沒有隨機抽的零件。每個小時過關後，箱子裡有 6 個零件，玩家自己挑 3 個。
## 被盤面推出去的零件會出現在下一箱裡（最多佔 2 格），要用名額挑回來，不挑就沒了；彈簧例外，直接回到桌上。
## 玩家自己蓋掉換下來的零件直接丟掉。桌上沒用到的零件會留在桌上。
##
## 之前留下的零件不能拆。新零件只能放在空格，或直接蓋在舊零件上把它換掉。
## 所以舊零件只會被盤面滑動帶著走，玩家擺的時候要想的是「滑完之後」的樣子。

const Parts = preload("res://scripts/parts.gd")
const Board = preload("res://scripts/board.gd")

const ROUNDS := 8
const HOURS := ["22:00", "23:00", "00:00", "01:00", "02:00", "03:00", "04:00", "05:00"]
## 每回合的目標分數。用自動玩家跑過再調（見 debug_tools.gd 的 --sim）。
const TARGETS := [2, 5, 10, 14, 19, 24, 30, 35]
const CRATE := 6                 # 每個小時箱子裡有幾個零件
const PICKS := 3                 # 可以從箱子裡帶走幾個
const CRATE_BASICS := 2          # 箱子裡至少有幾個基本零件（齒輪、傳動軸），確保接得了線
const CRATE_FALLEN := 2          # 被推出面板的零件最多佔箱子裡幾格
const FIRST_HAND := 4            # 第一回合桌上有幾個零件（兩顆齒輪加兩個基本零件）
const BASIC_IDS := ["gear", "gear", "shaft_h", "shaft_v"]   # 隨機給基本零件時從這裡抽（齒輪的機會是一半）
const START_SCRAP := 2           # 開局盤上有幾塊廢鐵
const FAULT_ROUNDS := [2, 4, 6, 8]
const VARIANT_CHANCE := 0.15     # 平常選零件時帶變體的機率（故障回合之後一定帶）

const FAULTS := {
	"low_pressure": {"name": "LOW PRESSURE", "desc": "Power reaches only 6 parts deep."},
	"damp_bells": {"name": "DAMP BELLS", "desc": "Each BELL counts only itself."},
	"pendulum": {"name": "PENDULUM SWING", "desc": "Two more rows shift."},
	"rust": {"name": "RUST CREEP", "desc": "Two parts seize up, like scrap."},
	"oil": {"name": "OIL LEAK", "desc": "No replacing old parts. Empty sockets only."},
	"boiler_shift": {"name": "BOILER SHIFT", "desc": "The boiler feeds the next row over."},
	"blackout": {"name": "BLACKOUT", "desc": "Lamps are out: no power lamps, no preview."},
	"jammed": {"name": "JAMMED", "desc": "The centre socket cannot be used."},
}

var rng := RandomNumberGenerator.new()
var board: Board
var hand: Array = []             # 桌上的零件
var carry: Array = []            # 下一回合開始時放到桌上的零件（剛挑的、彈回來的彈簧、桌上沒用到的）
var fallen: Array = []           # 這回合被推出面板的零件，會放進下一箱
var round_no := 0
var phase := "idle"              # place（擺放中）、pick（選零件）、won、lost
var fault := ""                  # 這回合的故障，沒有就是空字串
var fault_plan := {}             # 回合 → 故障
var shifts: Array = []           # 這回合點火時要滑動的排：[{axis, index, dir}]
var placed_now: Array = []       # 這回合放上去的零件 uid（可以自由收回）
var replaced := {}               # 這回合被蓋掉的舊零件：格子 → 零件（收回新零件時要放回去）
var bank := 0                    # 盤面推動時先拿到的分數（彈簧、滾輪）
var score := 0
var night_total := 0             # 這一晚每次點火的分數加起來（主畫面的最高分比的是它）
var offers: Array = []


func start(seed_value: int) -> void:
	rng.seed = seed_value
	night_total = 0
	board = Board.new()
	hand.clear()
	carry.clear()
	fallen.clear()
	# 開局的廢鐵，不放在鍋爐正前方那一格。
	var free: Array[int] = []
	for i in Board.N * Board.N:
		if i != Board.idx(2, 0):
			free.append(i)
	for n in START_SCRAP:
		var i: int = free.pop_at(rng.randi_range(0, free.size() - 1))
		board.cells[i] = Parts.make("scrap")
	# 故障回合：8 種裡隨機抽 4 種。
	var ids: Array = FAULTS.keys()
	fault_plan.clear()
	for r in FAULT_ROUNDS:
		fault_plan[r] = ids.pop_at(rng.randi_range(0, ids.size() - 1))
	round_no = 0
	shifts = []
	phase = "idle"


func target() -> int:
	return int(TARGETS[round_no - 1])


func hour() -> String:
	return HOURS[round_no - 1]


func next_fault() -> String:
	return str(fault_plan.get(round_no + 1, ""))


## 這回合有沒有提示：會接到動力的零件發亮、可以預覽滑動後的樣子。
## 停電（故障）時沒有提示，但滑動的箭頭還是看得到，不然點火就變成純粹碰運氣。
func hints_visible() -> bool:
	return fault != "blackout"


func _shift_count(r: int) -> int:
	var count := 0 if r <= 1 else (1 if r <= 4 else 2)
	if str(fault_plan.get(r, "")) == "pendulum":
		count += 2
	return count


func _plan_shifts(count: int) -> Array:
	var lines := []
	var used := {}
	while lines.size() < count:
		var axis := "row" if rng.randf() < 0.5 else "col"
		var index := rng.randi_range(0, Board.N - 1)
		var key := "%s%d" % [axis, index]
		if used.has(key):
			continue
		used[key] = true
		var dir := 1 if rng.randf() < 0.5 else -1
		# 鍋爐那一排只會往鍋爐的方向滑。往另一邊滑的話，鍋爐前面那格一定會變空，
		# 整台機器必定斷電，玩家怎麼擺都救不回來。
		if axis == "row" and index == board.boiler_row:
			dir = -1
		lines.append({"axis": axis, "index": index, "dir": dir})
	return lines


## 開始下一回合：套用故障、抽零件、決定這回合點火時哪幾排會滑動。
## 回傳 {rusted: [被鏽蝕的格子]}，給畫面演出用。
func begin_round() -> Dictionary:
	round_no += 1
	fault = str(fault_plan.get(round_no, ""))
	board.max_dist = 0
	board.damp_bells = false
	board.rusted = []
	board.jam_center = false
	board.boiler_row = 2
	bank = 0
	score = 0
	placed_now = []
	replaced = {}
	var report := {"rusted": []}

	# 1. 這回合的故障。
	match fault:
		"low_pressure":
			board.max_dist = 6
		"damp_bells":
			board.damp_bells = true
		"rust":
			var candidates: Array[int] = []
			for i in board.cells.size():
				if board.cells[i] != null and board.cells[i].id != "scrap":
					candidates.append(i)
			for n in 2:
				if candidates.is_empty():
					break
				var cell: int = candidates.pop_at(rng.randi_range(0, candidates.size() - 1))
				board.rusted.append(int(board.cells[cell].uid))
				report.rusted.append(cell)
		"boiler_shift":
			# 只換到隔壁那一排，原本的機器補一顆齒輪就接得回來。
			board.boiler_row = 1 if rng.randf() < 0.5 else 3
		"jammed":
			board.jam_center = true

	# 2. 桌上的零件：上一回合挑的、彈回來的彈簧、沒用到的。
	#    第一回合還沒挑過，固定給兩顆齒輪加兩個基本零件，讓玩家先學會接線。
	hand = carry
	carry = []
	if round_no == 1:
		hand.append(Parts.make("gear"))
		hand.append(Parts.make("gear"))
		while hand.size() < FIRST_HAND:
			hand.append(Parts.make(str(BASIC_IDS[rng.randi_range(0, BASIC_IDS.size() - 1)])))

	# 3. 這回合點火時要滑動哪幾排（第一回合不滑動，讓玩家先學會接線）。
	shifts = _plan_shifts(_shift_count(round_no))
	phase = "place"
	return report


## 格子 i 現在可以放零件嗎。回傳 "place"（空格）、"replace"（蓋掉之前留下的零件）、""（不行）。
func can_put(i: int) -> String:
	if phase != "place" or (board.jam_center and i == Board.CENTER):
		return ""
	var old = board.cells[i]
	if old == null:
		return "place"
	if placed_now.has(old.uid) or fault == "oil":
		return ""
	return "replace"


## 把桌上第 hand_index 個零件放到格子 i。格子上有舊零件就把它換下來，換下來的直接丟掉。
func place(hand_index: int, i: int) -> bool:
	if hand_index < 0 or hand_index >= hand.size():
		return false
	var how := can_put(i)
	if how == "":
		return false
	if how == "replace":
		var old: Dictionary = board.cells[i]
		replaced[i] = old
	var part: Dictionary = hand.pop_at(hand_index)
	board.cells[i] = part
	placed_now.append(part.uid)
	return true


## 這一格的零件拿得下來嗎：只有這回合剛放的可以。
func can_take(i: int) -> bool:
	return phase == "place" and board.cells[i] != null and placed_now.has(board.cells[i].uid)


## 把這回合剛放的零件收回桌上。它原本蓋掉的舊零件會放回原位。
func take(i: int) -> bool:
	if not can_take(i):
		return false
	var part: Dictionary = board.cells[i]
	placed_now.erase(part.uid)
	hand.append(part)
	board.cells[i] = null
	if replaced.has(i):
		var old: Dictionary = replaced[i]
		replaced.erase(i)
		board.cells[i] = old
	return true


## 盤面照這回合的預告滑動之後會變成什麼樣子（只試算，不改任何東西）。
## 回傳 {where: uid → 滑動後的格子, fell: uid → {from, axis, dir}（被推出盤外的）,
##        powered: 滑動後接得到動力的零件 uid, bank: 滑動時先拿到的分數, total: 滑動後點火的分數}。
func preview() -> Dictionary:
	var later: Board = board.copy()
	var fell := {}
	var banked := 0
	for line in shifts:
		var result: Dictionary = later.shift(line.axis, line.index, line.dir)
		banked += int(result.bank)
		for k in result.fell.size():
			fell[int(result.fell[k].uid)] = {"from": int(result.fell_from[k]), "axis": line.axis, "dir": int(line.dir)}
	var where := {}
	for i in later.cells.size():
		if later.cells[i] != null:
			where[int(later.cells[i].uid)] = i
	var fired: Dictionary = later.ignite(false)
	var powered := {}
	for i in fired.powered:
		powered[int(later.cells[i].uid)] = true
	return {"where": where, "fell": fell, "powered": powered, "bank": banked, "total": int(fired.total)}


## 點火：盤面先照預告滑動，再通電計分。
## 回傳 board.ignite() 的結果再加上 {shifts: [{line, result}], bank, score, target, passed}。
func ignite() -> Dictionary:
	var shift_report := []
	var moved := {}
	for line in shifts:
		var shifted: Dictionary = board.shift(line.axis, line.index, line.dir)
		bank += int(shifted.bank)
		for uid in shifted.moved_uids:
			moved[uid] = true
		for part in shifted.fell:
			if part.id == "spring":
				carry.append(part)      # 彈簧直接彈回桌上
			else:
				fallen.append(part)     # 其他的會出現在下一箱裡
		shift_report.append({"line": line, "result": shifted})
	# 鉚釘：這次滑動沒被帶走，就永久 +1。
	if not shifts.is_empty():
		for part in board.parts():
			if part.id == "rivet" and not moved.has(part.uid):
				part.perm = int(part.perm) + 1
	var result: Dictionary = board.ignite(true)
	score = int(result.total) + bank
	night_total += score
	result["shifts"] = shift_report
	result["bank"] = bank
	result["score"] = score
	result["target"] = target()
	result["passed"] = score >= target()
	carry.append_array(hand)    # 桌上沒用到的零件留在桌上
	hand = []
	shifts = []
	if not result.passed:
		phase = "lost"
	elif round_no >= ROUNDS:
		phase = "won"
	else:
		make_offers()
		phase = "pick"
	return result


## 玩家擁有的所有零件（盤上、桌上、待發的）。
func owned() -> Array:
	return board.parts() + hand + carry


## 準備這個小時的箱子：6 個零件，玩家挑 3 個。
##   1. 剛才被推出面板的零件先放進去（最多 2 個，成長比較多的優先），不挑就沒了。
##   2. 至少 2 個基本零件，確保接得了線。
##   3. 其他是特殊零件；玩家已經有的流派比較常出現；故障回合之後一定帶變體。
func make_offers() -> void:
	offers = []
	fallen.sort_custom(func(x: Dictionary, y: Dictionary) -> bool:
		var x_score := int(x.perm) + (5 if x.variant != "" else 0) + (3 if Parts.build(x) != "basic" else 0)
		var y_score := int(y.perm) + (5 if y.variant != "" else 0) + (3 if Parts.build(y) != "basic" else 0)
		return x_score > y_score)
	for part in fallen.slice(0, CRATE_FALLEN):
		part["fell"] = true
		offers.append(part)
	fallen = []
	for n in CRATE_BASICS:
		offers.append(Parts.make("gear" if n == 0 else str(BASIC_IDS[rng.randi_range(0, BASIC_IDS.size() - 1)])))
	var have := {}
	for part in owned():
		have[Parts.build(part)] = true
	var pool := {}
	for id in Parts.OFFER_IDS:
		var b: String = Parts.DEFS[id].build
		if b != "basic":
			pool[id] = 2.0 if have.has(b) else 1.0
	var after_fault := fault != ""
	while offers.size() < CRATE and not pool.is_empty():
		var id := str(_weighted(pool))
		pool.erase(id)
		var variant := ""
		if after_fault or rng.randf() < VARIANT_CHANCE:
			variant = str(_weighted(Parts.VARIANT_WEIGHTS))
			# 沒有意義的組合換成黃銅：已經不會動的零件加磁化、鈴加調音。
			if (variant == "magnet" and Parts.immovable(Parts.make(id))) or (variant == "tuned" and id == "bell"):
				variant = "brass"
		offers.append(Parts.make(id, variant))


func _weighted(weights: Dictionary) -> Variant:
	var sum := 0.0
	for key in weights:
		sum += float(weights[key])
	var roll := rng.randf() * sum
	for key in weights:
		roll -= float(weights[key])
		if roll <= 0.0:
			return key
	return weights.keys().back()


## 存檔：每個小時一開始（begin_round 之後、還沒擺任何零件）的整個狀態。
## 讀回來之後就是那個小時的開頭，亂數也接著原本的順序。
const SAVE_VERSION := 1


func to_save() -> Dictionary:
	return {
		"version": SAVE_VERSION, "rng_seed": rng.seed, "rng_state": rng.state, "next_uid": Parts._next_uid,
		"cells": board.cells.duplicate(true), "boiler_row": board.boiler_row, "max_dist": board.max_dist,
		"damp_bells": board.damp_bells, "rusted": Array(board.rusted), "jam_center": board.jam_center,
		"hand": hand.duplicate(true), "carry": carry.duplicate(true), "fallen": fallen.duplicate(true),
		"round_no": round_no, "fault": fault, "fault_plan": fault_plan.duplicate(true), "shifts": shifts.duplicate(true),
		"night_total": night_total,
	}


## 讀回存檔。內容不對（版本不同、缺資料）就回傳 false，什麼都不改。
func from_save(data: Dictionary) -> bool:
	for key in ["version", "rng_seed", "rng_state", "next_uid", "cells", "boiler_row", "max_dist", "damp_bells",
			"rusted", "jam_center", "hand", "carry", "fallen", "round_no", "fault", "fault_plan", "shifts"]:
		if not data.has(key):
			return false
	if int(data.version) != SAVE_VERSION or (data.cells as Array).size() != Board.N * Board.N:
		return false
	if int(data.round_no) < 1 or int(data.round_no) > ROUNDS:
		return false
	board = Board.new()
	for i in board.cells.size():
		board.cells[i] = data.cells[i]
	board.boiler_row = int(data.boiler_row)
	board.max_dist = int(data.max_dist)
	board.damp_bells = bool(data.damp_bells)
	board.rusted.assign(data.rusted)
	board.jam_center = bool(data.jam_center)
	hand = (data.hand as Array).duplicate(true)
	carry = (data.carry as Array).duplicate(true)
	fallen = (data.fallen as Array).duplicate(true)
	round_no = int(data.round_no)
	fault = str(data.fault)
	fault_plan = (data.fault_plan as Dictionary).duplicate(true)
	shifts = (data.shifts as Array).duplicate(true)
	night_total = int(data.get("night_total", 0))      # 舊的存檔沒有這一項，當成 0
	rng.seed = int(data.rng_seed)
	rng.state = int(data.rng_state)
	Parts._next_uid = maxi(Parts._next_uid, int(data.next_uid))
	placed_now = []
	replaced = {}
	bank = 0
	score = 0
	offers = []
	phase = "place"
	return true


## 這個小時要從箱子裡帶走幾個。
func picks_needed() -> int:
	return mini(PICKS, offers.size())


## 從箱子裡帶走零件。indices 是箱子裡的位置，數量要剛好是 picks_needed()，不能重複。
## 帶走的零件下一回合一開始就會放在桌上；沒帶走的就沒了。
func choose(indices: Array) -> bool:
	if phase != "pick" or indices.size() != picks_needed():
		return false
	var seen := {}
	for index in indices:
		if int(index) < 0 or int(index) >= offers.size() or seen.has(int(index)):
			return false
		seen[int(index)] = true
	for index in indices:
		var part: Dictionary = offers[int(index)]
		part.erase("fell")
		carry.append(part)
	offers = []
	phase = "between"
	return true
