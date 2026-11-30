# Dawnworks

*Every hour, the machine shifts.*

A puzzle game made for **GitHub Game Off 2026** (theme: **SHIFT**).

You are the night technician in a clock tower's engine room. Hang parts from your desk on the wall panel, run the boiler's power through them, and ignite to score. Each hour the tower gets one step closer to running again. Survive until 06:00 and see the dawn.

The twist: **the moment you ignite, the rows marked by arrows slide one socket first (SHIFT), and only then does the power flow.** You are not building the machine you see. You are building the machine it will become.

- Play in the browser: *(itch.io link coming with the submission)*
- Engine: Godot 4.6.2 (Compatibility renderer, exported for the web)
- Languages: English, Traditional Chinese

## How to play

| Action | Mouse / touch | Keyboard | Gamepad |
|---|---|---|---|
| Pick up a part from the desk | Click it | Q / E to switch | LB / RB to switch |
| Hang it on the panel | Click a socket (or drag and drop) | Arrows / WASD to move, Space to place | D-pad to move, A to place |
| Take back a part placed this hour | Click it | Move onto it, Space | Move onto it, A |
| Put the held part back | Right click | Esc | B |
| Preview the board after the shift | PREVIEW SHIFT button | V | X |
| Ignite (press twice) | IGNITE button or the boiler | Enter | Y |
| Pick 3 of the 6 parts in the crate | Click to select, then TAKE THESE 3 | Arrows, Space to select, Enter to take | D-pad, A to select, Y to take |
| Pause menu (works mid-animation too) | MENU button | Esc / P | Start / Back |
| Switch language | Settings → Language | Settings → Language | Settings → Language |

Rules in short:

- Power enters the left-most socket of the boiler's row and spreads one socket at a time. Gears pass power in all four directions, shafts only in a straight line, and parts like bells and springs receive power but do not pass it on.
- Parts closer to the boiler trigger first. Reach the hour's target score to move on.
- Amber arrows show which rows will slide at ignition. Parts pushed off the panel return in the next crate, if you take them back.
- Four kinds of special parts reward different plans: long chains, bells lined up in a row or column, parts that resist the shift, and parts that profit from it.
- Some hours bring a fault: low pressure, damp bells, rust, an oil leak, a blackout, and more.
- The night is saved at the start of every hour.

## Building from source

Requirements: Godot 4.6.2 and Git Bash (the helper scripts are Bash). Set `GODOT` to your Godot executable if it is not at the default path used in `tools/*.sh`.

```bash
tools/test.sh            # headless rule tests + a full bot-played night
tools/sim.sh 200         # balance simulation: win rate per play style
tools/shot.sh <name>     # fixed screenshots to build/shots/<name>/ (opens a window)
tools/export_web.sh      # web export to build/web/ and build/dawnworks-web.zip
```

Or open `godot/project.godot` in the Godot editor and press Play.

## Project layout

```
godot/            The game project
  scripts/
    # Rules (pure data, no scene: tested and simulated headless)
    parts.gd          Part and variant data. All part values live here.
    board.gd          Board rules: power flow, scoring, the shift.
    run_state.gd      One night: hours, targets, faults, the crate, save data.
    bot.gd            Greedy auto-player used by tests and balance simulation.
    # Game flow and interface
    main.gd           Game flow and what each action does; hands results to the scene.
    player_input.gd   Mouse, touch, keyboard, gamepad and stick -> actions.
    menu.gd           Title, settings and pause menus.
    hud.gd            On-screen text and buttons.
    audio.gd          Ambience and sound effects.
    save_store.gd     Night save, best records, volume and brightness.
    texts.gd          English / Traditional Chinese text and the settings file.
    # 3D scene
    world.gd          Engine room, lights, camera, positions, clock, boiler.
    part_models.gd    Part models, materials, outline, glow, spinning (world.parts).
    board_marks.gd    Arrows, lamps, cursor, held-part ghost, jam marker (world.marks).
    world_fx.gd       Steam / spark sprite sheets and score popups (world.fx).
    warm_up.gd        Draws every material once behind the title to avoid first-use stutter.
    # Verification
    debug_tools.gd    Entry for --autotest / --sim / --shot / --demo, scripted play in the scene.
    rule_tests.gd     Rule tests.
  assets/         Exported models, textures, sprite sheets, audio, font
art/              Blender and Python scripts that rebuild every model and effect
tools/            Test, simulation, screenshot and export scripts
docs/             Design notes, asset contract, progress log (in Traditional Chinese)
```

Rules (`board.gd`, `run_state.gd`, `parts.gd`) never touch the scene, so they can be tested and simulated headless. The scene only plays back what the rules decided.

## Credits

- Models, room, steam and sparks: generated by the Blender scripts in `art/`
- Textures: source images made with an image-generation tool, then processed by `art/fx/make_textures.py`
- Sound effects (CC0, from OpenGameArt): *Mechanical Sounds* by BMacZero, *Pleasing Bell Sound Effect* by Spring Spring, *Steam release sounds* by bart, *30 CC0 SFX loops* by rubberduck
- Font: Cubic 11, SIL Open Font License (`godot/assets/fonts/OFL.txt`)

Full details: [`docs/credits.md`](docs/credits.md).

## License

- Code (scripts, shaders, scenes, tools, Blender scripts): MIT
- Art (models, textures, sprite sheets, concept images): CC BY-NC 4.0
- Sound effects: CC0. Font: SIL OFL 1.1.

Details in [`LICENSE`](LICENSE).

---

## 中文說明

Game Off 2026 參賽作品，主題 SHIFT。你是鐘塔機房的夜班技師：把桌上的零件掛到牆上的面板，讓鍋爐的動力一路傳過去，點火得分。每過一個小時，鐘塔就修好一段；撐到 06:00 天亮，整座鐘就會重新運轉。

每次點火的那一刻，面板上箭頭指的那幾排會先滑動一格，然後才通電。所以擺零件時要想的是「滑完之後」的樣子。

開發文件（`docs/`）和程式註解都是繁體中文。設計看 `docs/design.md`，進度與已知問題看 `docs/status.md`。
