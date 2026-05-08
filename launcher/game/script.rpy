init -100 python:
    import os
    import sys
    import json
    import subprocess

    LAUNCHER_BASE = renpy.fsdecode(config.basedir)
    LAUNCHER_CFG = os.path.join(LAUNCHER_BASE, "launcher.cfg")

    def read_games_dir():
        path = "../games"
        try:
            with open(LAUNCHER_CFG, "r") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    if "=" in line:
                        key, _, value = line.partition("=")
                        if key.strip() == "games_dir":
                            value = value.strip()
                            if value:
                                path = value
        except IOError:
            pass

        if not os.path.isabs(path):
            path = os.path.join(LAUNCHER_BASE, path)
        return os.path.normpath(path)

    # Add the games directory to Ren'Py's image search path so we can load
    # icons from <games_dir>/<game_name>/icon.png as "<game_name>/icon.png".
    _initial_games_dir = read_games_dir()
    if os.path.isdir(_initial_games_dir):
        config.search_dirs = list(getattr(config, "search_dirs", []) or [])
        if _initial_games_dir not in config.search_dirs:
            config.search_dirs.append(_initial_games_dir)

    def write_games_dir(path):
        with open(LAUNCHER_CFG, "w") as f:
            f.write("games_dir = {}\n".format(path))

    def find_icon(game_dirname, game_path):
        # Returns a path relative to games_dir so Ren'Py's loader can find it
        # via config.search_dirs.
        for name in ("icon.png", "banner.png", "cover.png", "icon.jpg"):
            if os.path.exists(os.path.join(game_path, name)):
                return os.path.join(game_dirname, name).replace(os.sep, "/")
        return None

    def scan_games(games_dir):
        results = []
        if not os.path.isdir(games_dir):
            return results

        for entry in sorted(os.listdir(games_dir), key=str.lower):
            path = os.path.join(games_dir, entry)
            if not os.path.isdir(path):
                continue
            if not os.path.isdir(os.path.join(path, "game")):
                continue

            display_name = entry
            project_json = os.path.join(path, "project.json")
            if os.path.exists(project_json):
                try:
                    with open(project_json, "r") as f:
                        data = json.load(f)
                    display_name = data.get("display_name") or entry
                except (IOError, ValueError):
                    pass

            results.append({
                "name": entry,
                "display_name": display_name,
                "path": path,
                "icon": find_icon(entry, path),
            })
        return results

    def launch_game(path):
        cmd = [sys.executable, sys.argv[0], path]

        env = dict(os.environ)
        if hasattr(sys, "renpy_executable"):
            env = {k: v for k, v in env.items() if not k.startswith("PYTHON")}

        encoded_env = {}
        for k, v in env.items():
            if v is None:
                continue
            encoded_env[renpy.fsencode(k)] = renpy.fsencode(v)

        encoded_cmd = [renpy.fsencode(part) for part in cmd]

        try:
            proc = subprocess.Popen(encoded_cmd, env=encoded_env)
            proc.wait()
        except Exception as e:
            print("Failed to launch {}: {}".format(path, e))

        renpy.not_infinite_loop(30)

default games_dir = read_games_dir()
default games_list = []
default selected_game = None

screen game_list():
    tag launcher_main

    add Solid("#0a0a0a")

    vbox:
        xfill True
        yfill True
        spacing 0

        # Header.
        frame:
            background "#1a1a1a"
            xfill True
            ypadding 20
            xpadding 30
            has hbox
            xfill True

            text "Einky Launcher" size 42 color "#ffffff" yalign 0.5

            null width 30

            text "[games_dir]" size 18 color "#888888" yalign 0.5

        # Games area.
        frame:
            background None
            xfill True
            yfill True
            xpadding 30
            ypadding 20

            if not games_list:
                vbox:
                    xalign 0.5
                    yalign 0.5
                    spacing 20
                    text "No games found." size 32 color "#cccccc" xalign 0.5
                    text "Edit launcher.cfg to set games_dir." size 20 color "#888888" xalign 0.5
                    text "Current: [games_dir]" size 18 color "#666666" xalign 0.5
            else:
                viewport:
                    mousewheel True
                    draggable True
                    scrollbars "vertical"
                    xfill True
                    yfill True

                    vbox:
                        spacing 6
                        xfill True
                        for g in games_list:
                            button:
                                xfill True
                                padding (16, 14)
                                background "#1f1f1f"
                                hover_background "#2e6cdf"
                                action [SetVariable("selected_game", g), Return("launch")]

                                has hbox
                                spacing 20

                                if g["icon"]:
                                    add g["icon"] xysize (72, 72) yalign 0.5
                                else:
                                    frame:
                                        xysize (72, 72)
                                        background "#333333"
                                        yalign 0.5

                                text g["display_name"] size 28 color "#ffffff" yalign 0.5

        # Footer.
        frame:
            background "#1a1a1a"
            xfill True
            ypadding 14
            xpadding 30
            has hbox
            spacing 30

            text "[[Enter] Launch" size 18 color "#aaaaaa" yalign 0.5
            text "[[R] Refresh" size 18 color "#aaaaaa" yalign 0.5
            text "[[Esc] Quit" size 18 color "#aaaaaa" yalign 0.5

    key "K_r" action Return("refresh")
    key "K_F5" action Return("refresh")
    key "K_ESCAPE" action Quit(confirm=False)
    key "pad_back_press" action Quit(confirm=False)
    key "pad_y_press" action Return("refresh")


label start:
    $ games_list = scan_games(games_dir)

    while True:
        $ selected_game = None
        call screen game_list

        if _return == "launch" and selected_game is not None:
            $ launch_game(selected_game["path"])
            $ games_list = scan_games(games_dir)
        elif _return == "refresh":
            $ games_dir = read_games_dir()
            $ games_list = scan_games(games_dir)
        else:
            $ games_list = scan_games(games_dir)
