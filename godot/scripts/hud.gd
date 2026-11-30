extends Control
## 畫面上的文字與黑邊。直接畫在 1280×720 的視窗上（3D 畫面是 640×360 放大兩倍）。
## 字型是 11 點的像素字，所以字級只用 22、33、44、66、88，才會是整齊的方格。
## 這裡只負責畫；要顯示什麼由 main.gd 填進下面這些變數。
## 觸控裝置（手機）整個畫面會被縮小，所以 touch 為 true 時小字一律放大一級。

const T = preload("res://scripts/texts.gd")

const W := 1280.0
const H := 720.0
const TOP_BAR := 60.0
const BOTTOM_BAR := 92.0
const MARGIN := 20.0
const TAG_W := 292.0           # 選零件的吊牌寬度
const BTN_W := 232.0           # 右下角的動作按鈕
const BTN_H := 76.0
const BTN_ALT_H := 60.0
const BTN_GAP := 12.0
const WHITE := Color(0.93, 0.93, 0.9)
const DIM := Color(0.93, 0.93, 0.9, 0.6)
const AMBER := Color(1.0, 0.6, 0.15)
const INK := Color(0.16, 0.11, 0.07)
const PAPER := Color(0.78, 0.68, 0.5)

var font: Font
var paper_tex: Texture2D

var show_status := false       # 要不要顯示時間、目標、分數
var hour := ""
var target := 0
var score := 0
var top_center := ""           # 上方黑邊中間的字，例如 PICK ONE
var info_title := ""           # 下方黑邊：名稱（琥珀色）
var info_tags: Array = []      # 下方黑邊：名稱後面的分類標籤
var info_text := ""            # 下方黑邊：一句說明（白色）
var banner := ""               # 畫面中央的大字
var banner_sub := ""           # 大字下面的小字
var banner_note := ""          # 第三行（琥珀色）：結束畫面請玩家追蹤 SailSnail Games
var banner_color := WHITE
var title_mode := false        # 主畫面：大字放在畫面左邊
var tags: Array = []           # 選零件的吊牌：[{pos: 視窗座標, title, hot, picked}]
var fade := 0.0                # 整個畫面變黑的程度
var loading := false           # 剛打開遊戲、還在暖機：選單的位置寫「載入中」

var touch := false             # 觸控裝置：小字放大一級，吊牌和按鈕也跟著變大
var pad := false               # 最後一次是用手把操作：按鈕上和上方畫出手把的按鍵
var pad_hints: Array = []      # 上方中間的手把按鍵說明：[[按鍵, 說明], ...]
var main_glyph := ""           # 主要按鈕上的手把按鍵（例如 "Y"）
var guide := ""                # 開局引導：上方黑邊下面的一行字（空字串就不顯示）
var preview_blink := false     # 預覽按鈕閃爍（引導玩家按它）
var preview_glyph := ""

# 右下角（下方黑邊上面）的兩個按鈕，拇指按得到。
# 主要按鈕：擺放時是「點火」，選零件時是「帶走這 3 個」。次要按鈕在它上面：「預覽滑動」。
var main_label := ""           # 按鈕上的字；空字串就不顯示按鈕
var main_solid := false        # 實心（可以按了）；否則只有外框（還不能按，例如零件還沒選滿）
var main_blink := false        # 閃爍：等玩家再按一次確認
var main_hot := false          # 游標在按鈕上
var main_rect := Rect2()       # 按鈕的範圍（main.gd 用它判斷有沒有點到）
var preview_label := ""
var preview_active := false    # 實心（正在預覽）
var preview_hot := false
var preview_rect := Rect2()
var menu_button_rect := Rect2()  # 左上角選單鈕的範圍（只有遊戲中才有，主畫面是空的）
var menu_button_hot := false     # 游標在選單鈕上
var corner_label := ""         # 左上角那顆鈕的字；空字串就不畫這顆鈕

# 選單（主畫面、設定、暫停）。main.gd 每一幀填 menu_items；這裡畫出來，並記下每一項的範圍給 main.gd 判斷點到哪裡。
var menu_items: Array = []     # [{label, value（可以是空字串）, slider（左右可以調）}]
var menu_index := 0            # 現在選到第幾項（手把、鍵盤用；滑鼠指到也會改它）
var menu_title := ""           # 畫在面板上方的標題（暫停時才有）
var menu_center := false       # true：畫面變暗、選單在正中間（暫停）；false：畫在主畫面左邊
var menu_rects: Array = []     # 每一項：{row, minus, plus}（不是滑桿的 minus、plus 是空的 Rect2）

var _vignette: GradientTexture2D
var _top_fade: GradientTexture2D     # 上方不用整條黑邊，改成往上漸漸變黑，吊燈才露得出來


func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	font = load("res://assets/fonts/cubic_11.ttf")
	if ResourceLoader.exists("res://assets/tex/paper.png"):
		paper_tex = load("res://assets/tex/paper.png")
	var gradient := Gradient.new()
	gradient.set_color(0, Color(0, 0, 0, 0))
	gradient.set_color(1, Color(0, 0, 0, 0.6))
	gradient.set_offset(0, 0.45)
	_vignette = GradientTexture2D.new()
	_vignette.gradient = gradient
	_vignette.fill = GradientTexture2D.FILL_RADIAL
	_vignette.fill_from = Vector2(0.5, 0.5)
	_vignette.fill_to = Vector2(1.05, 0.5)
	_vignette.width = 160
	_vignette.height = 90
	var fade := Gradient.new()
	fade.set_color(0, Color(0, 0, 0, 0.82))
	fade.set_color(1, Color(0, 0, 0, 0))
	_top_fade = GradientTexture2D.new()
	_top_fade.gradient = fade
	_top_fade.fill_from = Vector2(0.5, 0.0)
	_top_fade.fill_to = Vector2(0.5, 1.0)
	_top_fade.width = 4
	_top_fade.height = 64


func _process(_delta: float) -> void:
	queue_redraw()


func text_width(text: String, font_size: int) -> float:
	return font.get_string_size(text, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size).x


## 小字的字級：觸控裝置放大一級。
func small() -> int:
	return 33 if touch else 22


## 一排標籤總共多寬（main.gd 和測試用它確認放得下）。
func tags_width(list: Array, font_size := 22) -> float:
	var total := 0.0
	for tag in list:
		total += text_width(str(tag), font_size) + 16.0 + 8.0
	return total


func _draw() -> void:
	draw_texture_rect(_vignette, Rect2(0, 0, W, H), false)
	draw_texture_rect(_top_fade, Rect2(0, 0, W, 104.0), false)
	draw_rect(Rect2(0, H - BOTTOM_BAR, W, BOTTOM_BAR), Color.BLACK)

	if show_status:
		draw_string(font, Vector2(MARGIN, 46), hour, HORIZONTAL_ALIGNMENT_LEFT, -1, 44, WHITE)
		if top_center == "":
			var right := T.t("TARGET %d / SCORE %d") % [target, score]
			draw_string(font, Vector2(W - 620 - MARGIN, 46), right, HORIZONTAL_ALIGNMENT_RIGHT, 620, 44,
					AMBER if score >= target else WHITE)
	if guide != "":
		pass                       # 引導那一行字畫在上方中間（_draw_guide），這裡不畫別的
	elif top_center != "":
		draw_string(font, Vector2(0, 46), top_center, HORIZONTAL_ALIGNMENT_CENTER, W, 44, WHITE)

	# 選單鈕：遊戲中放在時間右邊。主畫面沒有這顆鈕（語言在設定裡切換）。
	menu_button_rect = Rect2()
	if corner_label != "":
		var label_x := 176.0 if show_status else MARGIN
		var lang_size := small()
		menu_button_rect = Rect2(label_x - 8.0, 8.0, text_width(corner_label, lang_size) + 16.0, 44.0)
		draw_rect(menu_button_rect, AMBER if menu_button_hot else DIM, false, 2.0)
		draw_string(font, Vector2(label_x, 40.0 if touch else 38.0), corner_label, HORIZONTAL_ALIGNMENT_LEFT, -1, lang_size,
				AMBER if menu_button_hot else DIM)

	_draw_buttons()
	_draw_guide()
	_draw_info()
	for tag in tags:
		_draw_tag(tag)

	if banner != "":
		if title_mode:
			draw_string(font, Vector2(80, 196), banner, HORIZONTAL_ALIGNMENT_LEFT, -1, 88, banner_color)
			draw_string(font, Vector2(84, 248), banner_sub, HORIZONTAL_ALIGNMENT_LEFT, -1, 33, DIM)
		else:
			# 有第三行（結束畫面的追蹤呼籲）時，黑底往下加長
			draw_rect(Rect2(0, 256, W, 156 if banner_note == "" else 196), Color(0, 0, 0, 0.72))
			draw_string(font, Vector2(0, 332), banner, HORIZONTAL_ALIGNMENT_CENTER, W, 66, banner_color)
			draw_string(font, Vector2(0, 386), banner_sub, HORIZONTAL_ALIGNMENT_CENTER, W, 33, WHITE)
			if banner_note != "":
				draw_string(font, Vector2(0, 430), banner_note, HORIZONTAL_ALIGNMENT_CENTER, W, 28, AMBER)

	_draw_menu()
	if loading:
		var dots := ".".repeat(1 + int(Time.get_ticks_msec() / 400.0) % 3)
		draw_string(font, Vector2(84, 330), T.t("LOADING") + dots, HORIZONTAL_ALIGNMENT_LEFT, -1, 33, DIM)

	if fade > 0.0:
		draw_rect(Rect2(0, 0, W, H), Color(0, 0, 0, fade))


## 選單：一項一列。選到的那一列是琥珀色的底、黑字；其他是黑底白字。
## 滑桿（音量、亮度）右邊有「<  數值  >」，點左右兩格可以調。
func _draw_menu() -> void:
	menu_rects = []
	if menu_items.is_empty():
		return
	var size := 44 if touch else 33
	var row_h := 76.0 if touch else 62.0
	var w := 560.0 if touch else 460.0
	var x := 80.0
	var y := 270.0 if touch else 290.0
	if menu_center:
		draw_rect(Rect2(0, 0, W, H), Color(0, 0, 0, 0.62))
		w += 60.0
		var head := 84.0 if menu_title != "" else 0.0
		var total := head + row_h * menu_items.size()
		x = (W - w) * 0.5
		y = maxf(20.0, (H - total) * 0.5 - 20.0)
		var panel := Rect2(x - 28.0, y - 24.0, w + 56.0, total + 38.0)
		draw_rect(panel, Color(0.03, 0.025, 0.02, 0.92))
		draw_rect(panel, AMBER, false, 2.0)
		if menu_title != "":
			draw_string(font, Vector2(x, y + 50.0), menu_title, HORIZONTAL_ALIGNMENT_CENTER, w, 44, AMBER)
			y += head
	for k in menu_items.size():
		var item: Dictionary = menu_items[k]
		var row := Rect2(x, y + row_h * k, w, row_h - 12.0)
		var hot := k == menu_index
		if hot:
			draw_rect(row, AMBER)
		else:
			draw_rect(row, Color(0.0, 0.0, 0.0, 0.6))
			draw_rect(row, DIM, false, 2.0)
		var color := Color.BLACK if hot else WHITE
		var base := row.position.y + row.size.y * 0.5 + float(size) * 0.36
		draw_string(font, Vector2(row.position.x + 20.0, base), str(item.label), HORIZONTAL_ALIGNMENT_LEFT, -1, size, color)
		var value := str(item.get("value", ""))
		var minus := Rect2()
		var plus := Rect2()
		if bool(item.get("slider", false)):
			var bw := row.size.y
			var vw := maxf(text_width(value, size) + 24.0, 72.0)
			plus = Rect2(row.end.x - bw, row.position.y, bw, row.size.y)
			minus = Rect2(plus.position.x - vw - bw, row.position.y, bw, row.size.y)
			for arrow in [[minus, "<"], [plus, ">"]]:
				var r: Rect2 = arrow[0]
				draw_rect(r.grow(-6.0), color, false, 2.0)
				draw_string(font, Vector2(r.position.x, base), arrow[1], HORIZONTAL_ALIGNMENT_CENTER, r.size.x, size, color)
			draw_string(font, Vector2(minus.end.x, base), value, HORIZONTAL_ALIGNMENT_CENTER, vw, size, color)
		elif value != "":
			draw_string(font, Vector2(row.position.x, base), value, HORIZONTAL_ALIGNMENT_RIGHT, row.size.x - 20.0, size,
					color if hot else AMBER)
		menu_rects.append({"row": row, "minus": minus, "plus": plus})
	# 暫停時畫面整個變暗了，手把的按鍵說明要再畫一次在最上面。
	if menu_center and pad and not pad_hints.is_empty():
		_draw_hints(pad_hints, H - BOTTOM_BAR + 34.0, true)


## 右下角的按鈕：主要按鈕在下，預覽按鈕在它上面。
func _draw_buttons() -> void:
	var x := W - MARGIN - BTN_W
	var y := H - BOTTOM_BAR - BTN_GAP - BTN_H
	main_rect = Rect2()
	preview_rect = Rect2()
	if main_label != "":
		main_rect = Rect2(x, y, BTN_W, BTN_H)
		var lit := main_solid and not (main_blink and int(Time.get_ticks_msec() / 220.0) % 2 == 1)
		_draw_button(main_rect, main_label, lit, main_hot and main_solid, AMBER if main_solid else DIM, main_glyph if pad else "")
	if preview_label != "":
		preview_rect = Rect2(x, y - BTN_GAP - BTN_ALT_H, BTN_W, BTN_ALT_H)
		var flash := preview_blink and int(Time.get_ticks_msec() / 400.0) % 2 == 0
		_draw_button(preview_rect, preview_label, preview_active or flash, preview_hot, AMBER, preview_glyph if pad else "")


func _draw_button(rect: Rect2, text: String, solid: bool, hot: bool, color: Color, glyph := "") -> void:
	draw_rect(rect.grow(4.0), Color(0, 0, 0, 0.6))
	if solid:
		draw_rect(rect, Color(1.0, 0.78, 0.4) if hot else color)
	else:
		draw_rect(rect, Color(color.r, color.g, color.b, 0.25 if hot else 0.08))
		draw_rect(rect, color, false, 3.0)
	var area := rect
	if glyph != "":
		# 手把的按鍵畫在按鈕左邊，字往右讓
		var gw := _draw_glyph(Vector2(rect.position.x + 14.0, rect.position.y + rect.size.y * 0.5), glyph)
		area = Rect2(rect.position.x + gw + 18.0, rect.position.y, rect.size.x - gw - 22.0, rect.size.y)
	var size := 44 if text_width(text, 44) <= area.size.x - 20.0 else (33 if text_width(text, 33) <= area.size.x - 12.0 else 22)
	var base := area.position.y + area.size.y * 0.5 + float(size) * 0.36
	draw_string(font, Vector2(area.position.x, base), text, HORIZONTAL_ALIGNMENT_CENTER, area.size.x, size,
			Color.BLACK if solid else color)


## 開局引導：畫在上方黑邊的正中間（左邊是時間、右邊是分數），琥珀色的框和字，不蓋到面板。
## 手把的按鍵說明畫在下方黑邊的右邊。
func _draw_guide() -> void:
	if pad and not pad_hints.is_empty():
		_draw_hints(pad_hints, H - BOTTOM_BAR + 34.0, true)
	if guide == "":
		return
	# 放在左邊的選單鈕和右邊的分數中間的空位
	var left := menu_button_rect.end.x + 16.0
	var right := W - MARGIN - 16.0
	if show_status and top_center == "":
		right -= text_width(T.t("TARGET %d / SCORE %d") % [target, score], 44)
	var room := right - left
	var size := 33
	if text_width(guide, size) > room - 32.0:
		size = 22
	var w := minf(text_width(guide, size) + 32.0, room)
	var h := 48.0
	var rect := Rect2(left + (room - w) * 0.5, 6.0, w, h)
	draw_rect(rect, Color(0.0, 0.0, 0.0, 0.78))
	draw_rect(rect, AMBER, false, 2.0)
	draw_string(font, Vector2(rect.position.x, rect.position.y + h * 0.5 + float(size) * 0.36), guide,
			HORIZONTAL_ALIGNMENT_CENTER, w, size, AMBER)


## 手把按鍵的顏色（照一般手把的配色，玩家才認得出來）。
const GLYPH_COLORS := {
	"A": Color(0.36, 0.74, 0.3), "B": Color(0.88, 0.3, 0.25), "X": Color(0.3, 0.52, 0.94), "Y": Color(0.96, 0.78, 0.22),
}


## 畫一個手把按鍵：A、B、X、Y 是有顏色的圓，其他（LB、RB、START）是灰色的圓角方塊。
## left_mid 是左邊中間的點。回傳畫了多寬。
func _draw_glyph(left_mid: Vector2, key: String) -> float:
	var size := small()
	if GLYPH_COLORS.has(key):
		var r := 16.0 if touch else 13.0
		draw_circle(left_mid + Vector2(r, 0.0), r + 2.0, Color.BLACK)        # 黑邊：放在琥珀色按鈕上也看得清楚
		draw_circle(left_mid + Vector2(r, 0.0), r, GLYPH_COLORS[key])
		draw_string(font, left_mid + Vector2(0.0, float(size) * 0.36), key, HORIZONTAL_ALIGNMENT_CENTER, r * 2.0, size, Color.BLACK)
		return r * 2.0
	var w := text_width(key, size) + 14.0
	var h := 34.0 if touch else 28.0
	draw_rect(Rect2(left_mid + Vector2(0.0, -h * 0.5), Vector2(w, h)), Color(0.75, 0.75, 0.72))
	draw_string(font, left_mid + Vector2(0.0, float(size) * 0.36), key, HORIZONTAL_ALIGNMENT_CENTER, w, size, Color.BLACK)
	return w


## 一排手把按鍵說明，畫在 y 那一行。right 為 true 時靠右，否則置中。
func _draw_hints(hints: Array, y: float, right := false) -> void:
	var size := small()
	var total := 0.0
	for hint in hints:
		total += _glyph_width(str(hint[0])) + 8.0 + (text_width(str(hint[1]), size) + 22.0 if str(hint[1]) != "" else 0.0)
	var x := (W - MARGIN - total) if right else (W - total) * 0.5
	for hint in hints:
		x += _draw_glyph(Vector2(x, y), str(hint[0])) + 8.0
		if str(hint[1]) != "":
			draw_string(font, Vector2(x, y + float(size) * 0.36), str(hint[1]), HORIZONTAL_ALIGNMENT_LEFT, -1, size, WHITE)
			x += text_width(str(hint[1]), size) + 22.0


func _glyph_width(key: String) -> float:
	if GLYPH_COLORS.has(key):
		return 32.0 if touch else 26.0
	return text_width(key, small()) + 14.0


## 下方黑邊。有名稱時：第一行是名稱加分類標籤，第二行是一句說明。
## 沒有名稱時（操作提示）：最多兩行的說明。
func _draw_info() -> void:
	var top := H - BOTTOM_BAR
	var width := W - MARGIN * 2.0
	if info_title != "":
		var title_size := 44 if touch else 33
		draw_string(font, Vector2(MARGIN, top + (42.0 if touch else 38.0)), info_title, HORIZONTAL_ALIGNMENT_LEFT, -1,
				title_size, AMBER)
		var x := MARGIN + text_width(info_title, title_size) + 18.0
		for tag in info_tags:
			x = _draw_chip(Vector2(x, top + (6.0 if touch else 10.0)), str(tag), WHITE)
		# 說明盡量用大字一行寫完；真的太長才縮小成兩行。
		if text_width(info_text, 33) <= width:
			draw_string(font, Vector2(MARGIN, top + 80.0), info_text, HORIZONTAL_ALIGNMENT_LEFT, -1, 33, WHITE)
		else:
			draw_multiline_string(font, Vector2(MARGIN, top + 62.0), info_text, HORIZONTAL_ALIGNMENT_LEFT, width, 22, 2, WHITE)
	elif info_text != "":
		if text_width(info_text, 33) <= width * 1.9:
			draw_multiline_string(font, Vector2(MARGIN, top + 38.0), info_text, HORIZONTAL_ALIGNMENT_LEFT, width, 33, 2, DIM)
		else:
			draw_multiline_string(font, Vector2(MARGIN, top + 26.0), info_text, HORIZONTAL_ALIGNMENT_LEFT, width, 22, 3, DIM)


## 一個分類標籤：有框的小字。回傳下一個標籤的 x。
func _draw_chip(pos: Vector2, text: String, color: Color) -> float:
	var size := small()
	var chip_w := text_width(text, size) + 16.0
	var rect := Rect2(pos, Vector2(chip_w, 42.0 if touch else 32.0))
	draw_rect(rect, Color(color.r, color.g, color.b, 0.12))
	draw_rect(rect, color, false, 2.0)
	draw_string(font, pos + Vector2(8.0, 33.0 if touch else 25.0), text, HORIZONTAL_ALIGNMENT_LEFT, -1, size, color)
	return pos.x + chip_w + 8.0


## 選零件用的牛皮紙吊牌：只寫名稱。說明和分類標籤顯示在下方黑邊（點到或指到哪個零件就顯示哪個）。
## 已經選取的吊牌整張變成琥珀色。
func _draw_tag(tag: Dictionary) -> void:
	var title := str(tag.title)
	var size := small()
	var tag_h := 54.0 if touch else 40.0
	var tag_w := minf(TAG_W * (1.4 if touch else 1.0), text_width(title, size) + (58.0 if touch else 44.0))
	var pos: Vector2 = tag.pos - Vector2(tag_w * 0.5, 0.0)
	pos.x = clampf(pos.x, 8.0, W - tag_w - 8.0)
	var rect := Rect2(pos, Vector2(tag_w, tag_h))
	var picked := bool(tag.get("picked", false))
	if picked:
		draw_rect(rect, AMBER)
	elif paper_tex != null:
		draw_texture_rect(paper_tex, rect, false, Color(1.25, 1.2, 1.1))
	else:
		draw_rect(rect, PAPER)
	# 指著：白色粗框。選中：琥珀色底。兩種狀態不共用顏色。
	draw_rect(rect, WHITE if tag.hot else (AMBER if picked else Color(0.25, 0.18, 0.1)), false, 5.0 if tag.hot else 2.0)
	var mid := pos + Vector2(18.0 if touch else 14.0, tag_h * 0.5)
	if picked:
		# 已經選取：打一個勾
		var k := 1.4 if touch else 1.0
		draw_polyline(PackedVector2Array([mid + Vector2(-7, 0) * k, mid + Vector2(-2, 6) * k, mid + Vector2(8, -7) * k]),
				INK, 4.0 * k)
	else:
		draw_circle(mid, 5.0, INK)
	draw_string(font, pos + Vector2(36.0 if touch else 28.0, tag_h * 0.5 + float(size) * 0.36), title,
			HORIZONTAL_ALIGNMENT_LEFT, tag_w - 32, size, INK)
