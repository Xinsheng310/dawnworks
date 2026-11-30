extends Node
## 聲音：一直循環的機房背景聲，和一次一次的音效。
## 音效檔放在 assets/audio/<名稱>.ogg（或 .wav、.mp3）；沒有檔案就不出聲。

const DIR := "res://assets/audio/"
const AMBIENCE_DB := -14.0
const MAX_PLAYERS := 12          # 同時最多幾個音效（太多就不播新的）

var _streams := {}               # 名稱 → AudioStream（沒有檔案的是 null）
var _players: Array[AudioStreamPlayer] = []


func _ready() -> void:
	var stream := _stream("ambience") as AudioStreamOggVorbis
	if stream == null:
		return
	stream.loop = true
	var player := AudioStreamPlayer.new()
	player.stream = stream
	player.volume_db = AMBIENCE_DB
	add_child(player)
	player.play()


## 播放一個音效。pitch 是音高倍率，volume_db 是音量（0 是原本的大小）。
func play(sound: String, pitch := 1.0, volume_db := 0.0) -> void:
	var stream := _stream(sound)
	if stream == null:
		return
	var player: AudioStreamPlayer = null
	for candidate in _players:
		if not candidate.playing:
			player = candidate
			break
	if player == null:
		if _players.size() >= MAX_PLAYERS:
			return
		player = AudioStreamPlayer.new()
		add_child(player)
		_players.append(player)
	player.stream = stream
	player.pitch_scale = pitch
	player.volume_db = volume_db
	player.play()


func _stream(sound: String) -> AudioStream:
	if not _streams.has(sound):
		_streams[sound] = null
		for ext in ["ogg", "wav", "mp3"]:
			var path := "%s%s.%s" % [DIR, sound, ext]
			if ResourceLoader.exists(path):
				_streams[sound] = load(path)
				break
	return _streams[sound]
