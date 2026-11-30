extends RefCounted
## 盤面規則：5×5 的格子、傳動、點火計分、盤面 Shift。純資料，不碰畫面。
##
## 格子用一個數字表示：i = r * N + c（r=0 是最上排，c=0 是最左欄）。
## 動力從鍋爐進入 (boiler_row, 0) 這一格的左邊，一格一格往外傳；離鍋爐越近越先觸發。

const Parts = preload("res://scripts/parts.gd")

const N := 5
const CENTER := 12
const DIR_STEP := {"N": Vector2i(-1, 0), "E": Vector2i(0, 1), "S": Vector2i(1, 0), "W": Vector2i(0, -1)}
const OPPOSITE := {"N": "S", "E": "W", "S": "N", "W": "E"}

var cells: Array = []            # 25 格，空格是 null，其他是零件（Dictionary）
var boiler_row := 2
# 故障回合的限制（平常都是關的）
var max_dist := 0                # 大於 0 時，動力最多只傳這麼多格
var damp_bells := false          # 鈴只算自己
var rusted: Array[int] = []      # 這些零件（記 uid）這回合當成廢鐵。記零件不記格子，盤面滑動後才不會對錯
var jam_center := false          # 正中間那格不能用


func _init() -> void:
	cells.resize(N * N)


static func idx(r: int, c: int) -> int:
	return r * N + c


func copy() -> RefCounted:
	var other = get_script().new()
	for i in cells.size():
		other.cells[i] = null if cells[i] == null else (cells[i] as Dictionary).duplicate()
	other.boiler_row = boiler_row
	other.max_dist = max_dist
	other.damp_bells = damp_bells
	other.rusted = rusted.duplicate()
	other.jam_center = jam_center
	return other


## 這一格現在能不能放零件。
func can_place(i: int) -> bool:
	return cells[i] == null and not (jam_center and i == CENTER)


## 這一格對傳動來說是不是「斷掉的」（空格、廢鐵、被鏽蝕、被卡死）。
func _dead(i: int) -> bool:
	if cells[i] == null or rusted.has(cells[i].uid) or (jam_center and i == CENTER):
		return true
	var k := Parts.kind(cells[i])
	return k == "block" or k == "inert"


func _accepts(i: int, from_dir: String) -> bool:
	match Parts.kind(cells[i]):
		"gear", "recv":
			return true
		"shaft_h":
			return from_dir == "E" or from_dir == "W"
		"shaft_v":
			return from_dir == "N" or from_dir == "S"
	return false


func _sends(i: int) -> String:
	match Parts.kind(cells[i]):
		"gear":
			return "NESW"
		"shaft_h":
			return "EW"
		"shaft_v":
			return "NS"
	return ""


func _neighbor(i: int, dir: String) -> int:
	var step: Vector2i = DIR_STEP[dir]
	@warning_ignore("integer_division")
	var r := i / N + step.x
	var c := i % N + step.y
	if r < 0 or r >= N or c < 0 or c >= N:
		return -1
	return idx(r, c)


## 動力傳到哪些格子。回傳 {order: 觸發順序的格子, dist: 每格離鍋爐幾步}。
func power() -> Dictionary:
	var order: Array[int] = []
	var dist := {}
	var entry := idx(boiler_row, 0)
	if _dead(entry) or not _accepts(entry, "W"):
		return {"order": order, "dist": dist}
	dist[entry] = 1
	var frontier: Array[int] = [entry]
	while not frontier.is_empty():
		frontier.sort()
		order.append_array(frontier)
		var next: Array[int] = []
		for i in frontier:
			if max_dist > 0 and int(dist[i]) >= max_dist:
				continue
			for dir in _sends(i):
				var j := _neighbor(i, dir)
				if j < 0 or dist.has(j) or _dead(j) or not _accepts(j, OPPOSITE[dir]):
					continue
				dist[j] = int(dist[i]) + 1
				next.append(j)
		frontier = next
	return {"order": order, "dist": dist}


## 鈴所在的那一排加那一列，總共有幾個「算鈴」的零件（包含自己）。
func _bells_in_lines(i: int) -> int:
	if damp_bells:
		return 1
	@warning_ignore("integer_division")
	var r := i / N
	var c := i % N
	var count := 0
	var line: Array[int] = []
	for k in N:
		line.append(idx(r, k))        # 整排（包含自己）
		if k != r:
			line.append(idx(k, c))    # 整列（自己已經算過）
	for j in line:
		if cells[j] != null and not rusted.has(cells[j].uid) and Parts.counts_as_bell(cells[j]):
			count += 1
	return count


## 一個零件觸發一次值幾分。gears / triggered 是在它之前已經觸發的齒輪數與零件數。
func _value(i: int, gears: int, triggered: int) -> int:
	var part: Dictionary = cells[i]
	var pts := 0
	match part.id:
		"chain_gear":
			pts = gears
		"flywheel":
			@warning_ignore("integer_division")
			pts = triggered / Parts.FLYWHEEL_PER
		"worn_gear", "rivet", "slider":
			pts = int(part.perm)
		"bell":
			pts = Parts.BELL_VALUE * _bells_in_lines(i)
		"anchor":
			pts = Parts.ANCHOR_VALUE
		"gear":
			pts = Parts.GEAR_VALUE
		"spring", "roller":
			pts = Parts.FLOW_VALUE
	if part.variant == "brass":
		pts += Parts.BRASS_BONUS
	return pts


## 觸發一次：記下分數，磨合齒輪成長，並讓相鄰的音叉各加分（Parts.FORK_VALUE）。
func _fire(i: int, why: String, gears: int, triggered: int, powered: Dictionary, events: Array, commit: bool) -> int:
	var part: Dictionary = cells[i]
	var pts := _value(i, gears, triggered)
	events.append({"cell": i, "pts": pts, "why": why})
	if commit and part.id == "worn_gear":
		part.perm = int(part.perm) + 1
	var total := pts
	for dir in "NESW":
		var j := _neighbor(i, dir)
		if j >= 0 and powered.has(j) and cells[j].id == "tuning_fork":
			var fork_pts := Parts.FORK_VALUE + (Parts.BRASS_BONUS if cells[j].variant == "brass" else 0)
			events.append({"cell": j, "pts": fork_pts, "why": "fork"})
			total += fork_pts
	return total


## 點火：照動力到達的順序觸發每個零件。commit 為 false 時只試算，不改任何東西。
## 回傳 {events: [{cell, pts, why}], total, powered: 有接到動力的格子}。
func ignite(commit: bool) -> Dictionary:
	var flow := power()
	var order: Array[int] = flow.order
	var powered: Dictionary = flow.dist
	var events := []
	var total := 0
	var gears := 0
	var triggered := 0
	for i in order:
		var part: Dictionary = cells[i]
		var times := 2 if part.variant == "polished" else 1
		for t in times:
			total += _fire(i, "trigger" if t == 0 else "again", gears, triggered, powered, events, commit)
			if part.id == "chime":
				@warning_ignore("integer_division")
				var r := i / N
				for c in N:
					var j := idx(r, c)
					if powered.has(j) and cells[j].id == "bell":
						total += _fire(j, "chime", gears, triggered, powered, events, commit)
		triggered += 1
		if Parts.is_gear(part):
			gears += 1
	return {"events": events, "total": total, "powered": order}


## 盤面 Shift：把一排（axis="row"）或一列（axis="col"）往 dir 方向推一格。
## dir = +1 是往右或往下，−1 是往左或往上。推出盤外的零件掉下去。
## 不會被推動的零件留在原地，被它擋住的零件也不動。虎鉗所在的那一排整排不動。
## 回傳 {blocked, moves: [{from, to}], fell: [零件], moved_uids, events, bank}。
func shift(axis: String, index: int, dir: int) -> Dictionary:
	var result := {"blocked": false, "moves": [], "fell": [], "fell_from": [], "moved_uids": [], "events": [], "bank": 0}
	var line: Array[int] = []   # 從最前面（要掉出去的那一端）排到最後面
	for k in N:
		var pos := (N - 1 - k) if dir > 0 else k
		line.append(idx(index, pos) if axis == "row" else idx(pos, index))
	if axis == "row":
		for i in line:
			if cells[i] != null and cells[i].id == "vise":
				result.blocked = true
				return result
	var rollers: Array[int] = []
	for k in N:
		var i := line[k]
		var part = cells[i]
		if part == null or Parts.immovable(part):
			continue
		if k == 0:
			cells[i] = null
			result.fell.append(part)
			result.fell_from.append(i)
			result.moved_uids.append(part.uid)
			if part.id == "spring":
				var bonus := Parts.SPRING_FALL_BONUS + (Parts.BRASS_BONUS if part.variant == "brass" else 0)
				result.events.append({"cell": i, "pts": bonus, "why": "spring"})
				result.bank += bonus
			continue
		var target := line[k - 1]
		if cells[target] != null:
			continue   # 前面被擋住
		cells[target] = part
		cells[i] = null
		result.moves.append({"from": i, "to": target})
		result.moved_uids.append(part.uid)
		if part.id == "slider":
			part.perm = int(part.perm) + Parts.SLIDER_GROWTH
		elif part.id == "roller":
			rollers.append(target)
	# 滾輪被推動：相鄰的零件各觸發一次（不看動力，前面的齒輪數當 0）。
	for i in rollers:
		for d in "NESW":
			var j := _neighbor(i, d)
			if j < 0 or cells[j] == null:
				continue
			var k2 := Parts.kind(cells[j])
			if k2 == "block" or k2 == "inert":
				continue
			var times := 2 if cells[j].variant == "polished" else 1
			for t in times:
				var pts := _value(j, 0, 0)
				result.events.append({"cell": j, "pts": pts, "why": "roller"})
				result.bank += pts
				if cells[j].id == "worn_gear":
					cells[j].perm = int(cells[j].perm) + 1
	return result


## 盤上所有零件。
func parts() -> Array:
	var list := []
	for part in cells:
		if part != null:
			list.append(part)
	return list
