extends RefCounted
## 自動玩家：測試和調平衡用。做法是「貪心」：每次都把能讓分數變最高的那個零件放上去。
## 它不會提前規劃好幾步，所以比認真玩的真人弱一點，適合拿來抓目標分數的下限。

const Parts = preload("res://scripts/parts.gd")
const Board = preload("res://scripts/board.gd")
const RunState = preload("res://scripts/run_state.gd")

## 評估一個盤面：照預告滑動之後點火會拿幾分（看不到預告時，就當成不會滑動）。
static func _eval(board: Board, shifts: Array) -> float:
	var later: Board = board
	var banked := 0
	if not shifts.is_empty():
		later = board.copy()
		for line in shifts:
			banked += int(later.shift(line.axis, line.index, line.dir).bank)
	var fired: Dictionary = later.ignite(false)
	return float(fired.total) + float(banked) + 0.01 * float(fired.powered.size())


## 玩一回合的擺放階段（不含點火）。
## 貪心：一直放「最賺」的那一個（放空格，或蓋掉舊零件），直到再放也不會更好。
static func place_all(state: RunState) -> void:
	var board: Board = state.board
	var shifts: Array = state.shifts
	while not state.hand.is_empty():
		var best := _eval(board, shifts)
		var best_h := -1
		var best_i := -1
		for h in state.hand.size():
			for i in board.cells.size():
				if state.can_put(i) == "":
					continue
				var old = board.cells[i]
				board.cells[i] = state.hand[h]
				var value := _eval(board, shifts)
				board.cells[i] = old
				# 蓋掉舊零件要賺得比較明顯才做，不然很容易把之後用得到的零件換掉。
				var need := 0.0001 if old == null or old.id == "scrap" else 1.0
				if value > best + need:
					best = value
					best_h = h
					best_i = i
		if best_h < 0:
			break
		state.place(best_h, best_i)


## 從箱子裡挑零件。style 是偏好的流派（chain、bells、lock、flow）；"mixed" 是特殊零件都想要；
## "basic" 是只拿齒輪和傳動軸；"random" 是亂選。回傳要帶走的位置。
static func choose(state: RunState, style: String) -> Array[int]:
	var offers: Array = state.offers
	var need := state.picks_needed()
	var order: Array[int] = []
	for k in offers.size():
		order.append(k)
	if style == "random":
		for k in range(order.size() - 1, 0, -1):
			var j := state.rng.randi_range(0, k)
			var keep := order[k]
			order[k] = order[j]
			order[j] = keep
		return order.slice(0, need)
	# 盤上的齒輪不多時，接線用的齒輪比較重要。
	var gears_owned := 0
	for part in state.owned():
		if Parts.is_gear(part):
			gears_owned += 1
	var picked: Array[int] = []
	var gears_taken := 0
	while picked.size() < need:
		var best := -1
		var best_score := -1.0
		for k in order:
			if picked.has(k):
				continue
			var part: Dictionary = offers[k]
			var b := Parts.build(part)
			var s := 0.0
			if Parts.is_gear(part) and b == "basic":
				s = (2.6 if gears_owned + gears_taken < 6 else 1.4) - 0.5 * gears_taken
			elif b == "basic":
				s = 0.7
			elif style == "basic":
				s = 1.0 if Parts.is_gear(part) else 0.3
			elif b == style:
				s = 3.0
			elif style == "mixed":
				s = 2.4
			else:
				s = 1.0
			if part.variant != "":
				s += 0.5
			s += 0.15 * float(int(part.perm) - 1)   # 掉下來的零件如果已經成長過，比較值得撿回來
			if s > best_score:
				best_score = s
				best = k
		picked.append(best)
		if Parts.is_gear(offers[best]):
			gears_taken += 1
	return picked


## 自動玩完一整班。stop_on_fail 為 false 時，沒達標也繼續玩（用來看每回合自然能拿幾分）。
## 回傳 {won, reached: 過了幾回合, scores: 每回合的分數}。
static func play_run(seed_value: int, style: String, stop_on_fail := true) -> Dictionary:
	var state := RunState.new()
	state.start(seed_value)
	var scores: Array[int] = []
	var reached := 0
	var failed := false
	for r in RunState.ROUNDS:
		state.begin_round()
		place_all(state)
		var result: Dictionary = state.ignite()
		scores.append(int(result.score))
		if result.passed and not failed:
			reached += 1
		else:
			failed = true
			if stop_on_fail:
				break
			# 繼續玩下去看分數：當成有過關。
			if r < RunState.ROUNDS - 1:
				state._make_offers()
				state.phase = "pick"
		if state.phase == "pick":
			state.choose(choose(state, style))
	return {"won": reached == RunState.ROUNDS, "reached": reached, "scores": scores}
