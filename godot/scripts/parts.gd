extends RefCounted

const T = preload("res://scripts/texts.gd")
## 零件與變體的資料表。零件數值只改這裡。
##
## kind 決定零件怎麼傳動：
##   gear   四面都能接、也都能傳出去
##   shaft_h / shaft_v  只接、只傳軸的兩端
##   recv   四面都能接，但不往外傳（鈴、彈簧這類）
##   block  擋路，不接也不傳（廢鐵）
##   inert  不需要動力，也不會被觸發（虎鉗）

const GEAR_VALUE := 1          # 齒輪每次觸發的分數
const BELL_VALUE := 4          # 鈴：每個同排同列的鈴給幾分
const SPRING_FALL_BONUS := 5   # 彈簧被推出盤外
const BRASS_BONUS := 1         # 黃銅變體每次觸發多幾分
const SLIDER_GROWTH := 3       # 滑塊每被推一次永久多幾分
const ANCHOR_VALUE := 3        # 錨每次觸發的分數
const FORK_VALUE := 3          # 音叉：相鄰零件每觸發一次給幾分
const FLOW_VALUE := 2          # 彈簧、滾輪每次觸發的分數
const FLYWHEEL_PER := 2        # 飛輪：前面每幾個零件 +1

const DEFS := {
	"gear": {"name": "GEAR", "kind": "gear", "build": "basic", "model": "gear",
		"desc": "+1."},
	"shaft_h": {"name": "SHAFT", "kind": "shaft_h", "build": "basic", "model": "shaft",
		"desc": "No points. Passes power left and right."},
	"shaft_v": {"name": "SHAFT", "kind": "shaft_v", "build": "basic", "model": "shaft",
		"desc": "No points. Passes power up and down."},
	"scrap": {"name": "SCRAP", "kind": "block", "build": "basic", "model": "scrap",
		"desc": "Cover it with a new part to throw it away."},
	# 長鏈：路越長越好
	"chain_gear": {"name": "CHAIN GEAR", "kind": "gear", "build": "chain", "model": "chain_gear",
		"desc": "+1 per GEAR triggered before it."},
	"flywheel": {"name": "FLYWHEEL", "kind": "recv", "build": "chain", "model": "flywheel",
		"desc": "+1 per 2 parts triggered before it."},
	"worn_gear": {"name": "WORN GEAR", "kind": "gear", "build": "chain", "model": "worn_gear",
		"desc": "+%d. Each trigger adds +1 forever."},
	# 共鳴：同一排、同一列對齊
	"bell": {"name": "BELL", "kind": "recv", "build": "bells", "model": "bell",
		"desc": "+4 per BELL in its row and column."},
	"tuning_fork": {"name": "TUNING FORK", "kind": "recv", "build": "bells", "model": "tuning_fork",
		"desc": "+3 each time a neighbour triggers."},
	"chime": {"name": "CHIME", "kind": "recv", "build": "bells", "model": "chime",
		"desc": "Rings each BELL in its row again."},
	# 鎖死：對抗盤面 Shift
	"anchor": {"name": "ANCHOR", "kind": "gear", "build": "lock", "model": "anchor",
		"desc": "+3."},
	"rivet": {"name": "RIVET", "kind": "recv", "build": "lock", "model": "rivet",
		"desc": "+%d. Each shift it sits out adds +1 forever."},
	"vise": {"name": "VISE", "kind": "inert", "build": "lock", "model": "vise",
		"desc": "Its whole row never shifts."},
	# 流動：利用盤面 Shift
	"slider": {"name": "SLIDER", "kind": "recv", "build": "flow", "model": "slider",
		"desc": "+%d. Each time it shifts adds +3 forever."},
	"spring": {"name": "SPRING", "kind": "recv", "build": "flow", "model": "spring",
		"desc": "+2. Pushed off the panel: +5, back to desk."},
	"roller": {"name": "ROLLER", "kind": "recv", "build": "flow", "model": "roller",
		"desc": "+2. When shifted, triggers its neighbours."},
}

const VARIANTS := {
	"brass": {"name": "BRASS", "desc": "+1 per trigger."},
	"polished": {"name": "POLISHED", "desc": "Triggers twice."},
	"magnet": {"name": "MAGNETIC", "desc": "Never shifts."},
	"tuned": {"name": "TUNED", "desc": "Counts as a BELL."},
}

## 選零件時會出現的零件（廢鐵不會出現）。
const OFFER_IDS := ["gear", "shaft_h", "shaft_v", "chain_gear", "flywheel", "worn_gear", "bell",
		"tuning_fork", "chime", "anchor", "rivet", "vise", "slider", "spring", "roller"]
const VARIANT_WEIGHTS := {"brass": 4, "tuned": 3, "magnet": 3, "polished": 1}

static var _next_uid := 1


static func make(id: String, variant := "") -> Dictionary:
	assert(DEFS.has(id), "沒有這個零件：" + id)
	var part := {"id": id, "variant": variant, "perm": 1, "uid": _next_uid}
	_next_uid += 1
	return part


static func kind(part: Dictionary) -> String:
	return DEFS[part.id].kind


static func build(part: Dictionary) -> String:
	return DEFS[part.id].build


## 是不是「齒輪類」（鏈齒輪用來數前面有幾顆齒輪）。
static func is_gear(part: Dictionary) -> bool:
	return DEFS[part.id].kind == "gear"


## 鈴在數「同排同列有幾個鈴」時，這個零件算不算一個鈴。
static func counts_as_bell(part: Dictionary) -> bool:
	return part.id == "bell" or part.variant == "tuned"


## 盤面 Shift 時不會被推動的零件。
static func immovable(part: Dictionary) -> bool:
	return part.id == "anchor" or part.id == "vise" or part.variant == "magnet"


## 顯示用的名稱，例如「BRASS BELL」。
static func title(part: Dictionary) -> String:
	var text := T.t(str(DEFS[part.id].name))
	if part.variant != "":
		text = T.t("%s %s") % [T.t(str(VARIANTS[part.variant].name)), text]
	return text


## 顯示用的一句說明。會成長的零件把目前的數值填進去。
static func describe(part: Dictionary) -> String:
	var text := T.t(str(DEFS[part.id].desc))
	if text.contains("%d"):
		text = text % int(part.perm)
	if part.variant != "":
		text = T.t("%s  %s") % [text, T.t(str(VARIANTS[part.variant].desc))]
	return text


## 零件的分類標籤（英文原文，顯示時再翻譯）。規則裡提到的「齒輪」「鈴」就是看這些標籤：
##   GEAR          算一顆齒輪（鏈齒輪會數它）
##   BELL          算一個鈴（鈴和編鐘會數它；調音的零件也算）
##   PASSES POWER  接到動力後會再往外傳
##   NO PASS       接得到動力，但不會再往外傳
##   BLOCKS        擋住動力
##   FIXED         盤面滑動時不會動（錨、虎鉗、磁化的零件）
##   GROWS         分數會永久成長
static func tags(part: Dictionary) -> Array[String]:
	var list: Array[String] = []
	var k := kind(part)
	if k == "gear":
		list.append("GEAR")
	if counts_as_bell(part):
		list.append("BELL")
	match k:
		"gear", "shaft_h", "shaft_v":
			list.append("PASSES POWER")
		"recv":
			list.append("NO PASS")
		"block", "inert":
			list.append("BLOCKS")
	if immovable(part):
		list.append("FIXED")
	if part.id in ["worn_gear", "rivet", "slider"]:
		list.append("GROWS")
	return list
