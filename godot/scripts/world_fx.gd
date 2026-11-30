extends RefCounted
## 特效：Blender 算好的序列圖（蒸汽、火花），和從零件上跳出來的分數。程式只負責播放。
## 由 world.gd 建立（world.fx）。

const World = preload("res://scripts/world.gd")

var world: World
var _textures := {}              # 序列圖檔名 → 貼圖（沒有檔案的是 null）


func _init(owner_world: World) -> void:
	world = owner_world


## 播放一張 4×4 的序列圖（Blender 算好的），播完自己消失。loop 為 true 時一直循環。
func play(file: String, at: Vector3, size: float, seconds: float, loop := false) -> Sprite3D:
	var sprite := sprite(file, size)
	if sprite == null:
		return null
	sprite.position = at
	world.add_child(sprite)
	var tween := sprite.create_tween()
	if loop:
		tween.set_loops()
	tween.tween_method(func(f: float) -> void: sprite.frame = mini(int(f), 15), 0.0, 16.0, seconds)
	if not loop:
		tween.tween_callback(sprite.queue_free)
	return sprite


## 一張 4×4 序列圖的 Sprite3D（還沒加進場景）。沒有這張圖就回傳 null。
func sprite(file: String, size: float) -> Sprite3D:
	if not _textures.has(file):
		var path := "res://assets/fx/%s.png" % file
		_textures[file] = load(path) if ResourceLoader.exists(path) else null
	var tex: Texture2D = _textures[file]
	if tex == null:
		return null
	var sprite := Sprite3D.new()
	sprite.texture = tex
	sprite.hframes = 4
	sprite.vframes = 4
	sprite.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	sprite.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
	sprite.shaded = false
	sprite.pixel_size = size / (float(tex.get_width()) / 4.0)
	sprite.layers = World.FRONT
	return sprite


## 從零件上跳出來的分數。
func popup(at: Vector3, text: String, color: Color) -> void:
	var label := popup_label(text, color)
	label.position = at + Vector3(0.25, 0.3, 0.6)
	world.add_child(label)
	var tween := label.create_tween()
	tween.tween_property(label, "position:y", label.position.y + 0.7, 0.7)
	tween.parallel().tween_property(label, "modulate:a", 0.0, 0.7).set_ease(Tween.EASE_IN).set_trans(Tween.TRANS_QUAD)
	tween.tween_callback(label.queue_free)


func popup_label(text: String, color: Color) -> Label3D:
	var label := Label3D.new()
	label.text = text
	label.font = world.font
	label.font_size = 44
	label.pixel_size = 0.016
	label.outline_size = 12
	label.outline_modulate = Color(0.0, 0.0, 0.0)
	label.modulate = color
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.no_depth_test = true
	label.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
	label.layers = World.FRONT
	return label
