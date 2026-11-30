# Credits

## Sound effects

All sound effects are CC0 (public domain), downloaded from OpenGameArt on 2026-11-28.
`art/audio/make_audio.sh` turns the original files into the game's sounds.

| In game | File (`godot/assets/audio/`) | Original file | Pack |
|---|---|---|---|
| Hang a part | `place.ogg` | `lightclunk1.wav` | Mechanical Sounds |
| Take a part back | `take.ogg` | `squeakyclick1.wav` | Mechanical Sounds |
| Scrap a part | `drop.ogg` | `clank1.wav` | Mechanical Sounds |
| UI click, first ignite press | `ui.ogg` | `lightclunk2.wav` | Mechanical Sounds |
| Panel shift | `shift.ogg` | `rattle1.wav` | Mechanical Sounds |
| Missed target | `fail.ogg` | `mechanical1.wav` (slowed to 0.6x) | Mechanical Sounds |
| Part scores (pitch rises with the chain) | `tick.ogg` | `mechanical2.wav` | Mechanical Sounds |
| Bell and chime scores | `bell.ogg` | `pleasing-bell.wav` (slowed to 0.5x) | Pleasing Bell Sound Effect |
| Hour chime | `hour.ogg` | `pleasing-bell.wav` (slowed to 0.25x) | Pleasing Bell Sound Effect |
| Boiler ignition | `ignite.ogg` | `steam hisses - Marker #1.wav` | Steam release sounds |
| Steam on clearing an hour | `steam.ogg` | `steam hisses - Marker #3.wav` | Steam release sounds |
| Machinery during ignition | `gears.ogg` | `machine_06.ogg` (faded out) | 30 CC0 SFX loops |
| Engine room ambience (loop) | `ambience.ogg` | `ambient_01.ogg` | 30 CC0 SFX loops |

Packs:
- *Mechanical Sounds* by BMacZero: https://opengameart.org/content/mechanical-sounds
- *Pleasing Bell Sound Effect* by Spring Spring: https://opengameart.org/content/pleasing-bell-sound-effect
- *Steam release sounds* by bart: https://opengameart.org/content/steam-release-sounds
- *30 CC0 SFX loops* by rubberduck: https://opengameart.org/content/30-cc0-sfx-loops

## Font

Cubic 11, SIL Open Font License 1.1. License text in `godot/assets/fonts/OFL.txt`.

## Models, engine room, steam and sparks

Made for this game by the Blender scripts in `art/parts/`, `art/room/`, `art/fx/` and `art/lookdev/`.

## Textures

Source images came from an image-generation tool and were processed into tiling 256×256 textures by `art/fx/make_textures.py`.
