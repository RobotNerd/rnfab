# OpenCode adapter

Makes the skills and the Kaneo and Outline MCP servers available in OpenCode, once per
machine. It needs OpenCode 2. Install the `rnfab` command first, as in the repo's `README.md`.

## Install the skills

1. Clone the repo. Skip this if the clone is already there for Codex:

   ```bash
   git clone https://github.com/RobotNerd/rnfab ~/.local/share/rnfab
   ```

2. Create the folder OpenCode reads your skills from:

   ```bash
   mkdir -p ~/.config/opencode/skills
   ```

3. Link the whole `skills` folder into it. Don't link each skill on its own: the skills read
   `capabilities.md` from the folder above them.

   ```bash
   ln -sfn ~/.local/share/rnfab/skills ~/.config/opencode/skills/rnfab
   ```

4. Start the background server, or restart it if it is running:

   ```bash
   opencode service restart
   ```

5. Check that OpenCode finds them. This makes no model call:

   ```bash
   opencode api GET /api/skill | grep -oE '"id": ?"(draw|groom|plan|setup|work)"' | sort -u
   ```

   A good result has one line each for `draw`, `groom`, `plan`, `setup`, and `work`. The server loads
   skills after it starts, so if the result is empty, run the command again.

## Add the MCP servers

1. Add the `mcp` settings in `opencode.json`, next to this file, to
   `~/.config/opencode/opencode.json`. Replace both URLs with your own. If that file doesn't
   exist, create it with the whole content.

2. Restart the server, so it reads the settings:

   ```bash
   opencode service restart
   ```

3. Check that OpenCode lists `kaneo` and `outline`. If it says none are configured, the server
   is still loading, so run the command again:

   ```bash
   opencode mcp list
   ```

4. Sign in to Kaneo, in the browser the command opens:

   ```bash
   opencode mcp auth kaneo
   ```

5. Sign in to Outline:

   ```bash
   opencode mcp auth outline
   ```

## Use a skill

Type `@` and the skill's name:

```text
@work KEY-12 KEY-13
```

## Upgrade

```bash
git -C ~/.local/share/rnfab pull --ff-only
```

Then upgrade the `rnfab` command, and start a new session.
