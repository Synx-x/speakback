# speakback for herdr

This herdr plugin watches the speech of the focused Claude Code pane. Press `prefix+s` and a popup opens over the pane. It shows the clip playing as a wave and the chat's timeline as a rail, the same view as the pane's timeline in Claude Code.

| Key | What it does |
| --- | --- |
| `↑` `↓` or `j` `k` | Pick a clip. |
| Enter or `c` | Play from the picked clip through the rest of the chat. |
| `a` | Play only the picked clip. |
| Space or `h` | Pause, or resume where it stopped. |
| `w` | Make the picked clip again with the current voice. |
| `z` | Remove the picked clip. |
| `x` | Stop speech. |
| Esc or `q` | Close the popup. |

The speakback daemon also badges the pane whose chat is speaking. The badge reads `▶ 3.1s/6.0s` while a clip plays and `⏸ 2.4s` while one waits on pause. The Agent sidebar shows it wherever the row layout names `$speakback`.

## Install

```sh
herdr plugin link /path/to/speakback/herdr-plugin
```

Then add the key and the sidebar token to `~/.config/herdr/config.toml`, and run `herdr server reload-config`:

```toml
[[keys.command]]
key = "prefix+s"
type = "popup"
command = "speakback watch --herdr"
description = "speakback watcher"
width = "70%"
height = "60%"

[ui.sidebar.agents]
rows = [
  ["state_icon", "machine", "workspace", "tab"],
  ["agent", "$speakback"],
]
```

The popup reads `HERDR_ACTIVE_PANE_ID`, so it shows the chat of the pane it opened over. Outside herdr, `speakback watch --session <id>` shows one chat in any terminal.
