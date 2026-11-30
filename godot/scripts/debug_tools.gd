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
const RuleTests = preload("res://scripts/rule_tests.gd")

const STYLES := ["chain", "bells", "lock", "flow", "mixed", "basic", "random"]

var main: Node                   # main.gd：自動玩、截圖、展示時直接操作它的狀態（驗收工具才可以這樣做）


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	if args.has("--autotest"):
		_autotest.call_deferred()
	var i := args.find("--sim")
	if i >= 0 and i + 1 < args.size():
		_sim.call_deferred(int(args[i + 1]))
	i = args.find("--demo")
	if i >= 0:
		_demo.call_deferred(args[i + 1] if i + 1 < args.size() and not args[i + 1].begins_with("--") else "chain")
	i = args.find("--shot")
	if i >= 0 and i + 1 < args.size():
		_shots.call_deferred(args[i + 1])


## --autotest：規則測試（rule_tests.gd），再讓自動玩家在真正的場景裡快轉玩完一整晚。
func _autotest() -> void:
	var tests := RuleTests.new()
	tests.run()
	tests.check(await _scene_selftest(), "場景內自動玩一整班，沒有程式錯誤")
	print("[test] 通過 %d 項，失敗 %d 項" % [tests.passes, tests.fails])
	get_tree().quit(1 if tests.fails > 0 else 0)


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


# ---------------------------------------------------------------- 在場景裡自動玩

## 自動測試：在真正的場景裡讓自動玩家快轉玩完一整班。
func _scene_selftest() -> bool:
	main.speed = 40.0
	await main.start_run(false)
	var guard := 0
	while main.phase not in ["won", "lost"] and guard < 12:
		guard += 1
		Bot.place_all(main.state)
		main._sync_nodes()
		main._refresh_power()
		await main._ignite()
		if main.phase == "pick":
			main.picked = Bot.choose(main.state, "chain")
			await main._confirm_pick()
	print("[test] 場景內自動玩到第 %d 回合，結果 %s" % [main.state.round_no, main.phase])
	return main.phase in ["won", "lost"] and main.state.round_no >= 1


func _snap(folder: String, shot_name: String) -> void:
	for n in 8:
		await get_tree().process_frame
	await RenderingServer.frame_post_draw
	get_viewport().get_texture().get_image().save_png(folder.path_join(shot_name + ".png"))
	print("[shot] ", shot_name)


## 固定畫面的截圖。
func _shots(folder: String) -> void:
	await _snap(folder, "01_title")
	main.world.set_pose("game")
	main.world.set_dawn(1.0)
	main.world.set_clock(6.0)
	await get_tree().create_timer(1.0).timeout
	await _snap(folder, "00_dawn")
	main.speed = 40.0
	await main.start_run(false)
	await main._wait(1.0)
	await _snap(folder, "02_round1_desk")
	main.hover_locked = true
	main.held_uid = main.state.hand[0].uid
	main.hover_cell = Board.idx(2, 0)
	await main._wait(1.0)
	await _snap(folder, "03_holding")
	main.held_uid = -1
	main.hover_cell = -1
	var rounds := 0
	while main.phase not in ["won", "lost"] and rounds < 8:
		rounds += 1
		Bot.place_all(main.state)
		main._sync_nodes()
		main._refresh_power()
		await main._wait(2.0)
		await _snap(folder, "r%d_a_placed" % main.state.round_no)
		if not main.state.shifts.is_empty() and main.state.hints_visible():
			main.preview_on = true
			await main._wait(1.5)
			await _snap(folder, "r%d_p_preview" % main.state.round_no)
			main.preview_on = false
			await main._wait(1.0)
		main.speed = 1.0
		main._ignite()
		await get_tree().create_timer(0.75).timeout
		await _snap(folder, "r%d_b1_shift" % main.state.round_no)
		await get_tree().create_timer(1.9).timeout
		await _snap(folder, "r%d_b2_power" % main.state.round_no)
		main.speed = 40.0
		while main.busy:
			await get_tree().process_frame
		if main.phase == "pick":
			await main._wait(1.0)
			main.picked = Bot.choose(main.state, "bells")
			main.read_offer = main.picked[0]
			await main._wait(0.5)
			await _snap(folder, "r%d_c_pick" % main.state.round_no)
			await main._confirm_pick()
			await main._wait(1.0)
	await main._wait(8.0)
	await _snap(folder, "99_result")
	get_tree().quit()


## 展示：自動玩家用正常速度玩一整班，零件一個一個掛上去（搭配 --write-movie 錄影）。
func _demo(style: String) -> void:
	await get_tree().create_timer(2.5).timeout
	await main.start_run(true)
	while main.phase not in ["won", "lost"]:
		await get_tree().create_timer(1.2).timeout
		var before := {}
		for uid in main.nodes:
			before[uid] = int(main.nodes[uid].get_meta("cell"))
		Bot.place_all(main.state)
		# 自動玩家已經決定好了；畫面上先讓被換掉的零件掉下去，再讓新零件一個一個移過去。
		main._drop_missing()
		await get_tree().create_timer(0.4).timeout
		main.hover_locked = true
		for i in main.state.board.cells.size():
			var part = main.state.board.cells[i]
			if part == null or not main.nodes.has(part.uid) or int(before.get(part.uid, -1)) == i:
				continue
			main.held_uid = part.uid
			main.hover_cell = i
			main.hud.info_title = Parts.title(part)
			await get_tree().create_timer(0.45).timeout
			main.nodes[part.uid].set_meta("cell", i)
			main.held_uid = -1
			main.audio.play("place")
			await get_tree().create_timer(0.2).timeout
		main.hover_cell = -1
		main.hover_locked = false
		main._sync_nodes()
		main._refresh_power()
		await get_tree().create_timer(1.0).timeout
		if main._can_preview():
			# 點火前先按「預覽滑動」給觀眾看零件會被推到哪裡，再切回現在
			main._toggle_preview()
			await get_tree().create_timer(1.8).timeout
			main._toggle_preview()
			await get_tree().create_timer(0.8).timeout
		await main._ignite()
		if main.phase == "pick":
			# 一個一個選給觀眾看，再按「帶走」。
			for index in Bot.choose(main.state, style):
				main.read_offer = index
				await get_tree().create_timer(0.7).timeout
				main._toggle_pick(index)
			await get_tree().create_timer(0.9).timeout
			await main._confirm_pick()
	await get_tree().create_timer(7.0).timeout
	get_tree().quit()
