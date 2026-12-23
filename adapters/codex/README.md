# Codex adapter

Makes the skills and the Kaneo and Outline MCP servers available in Codex, once per machine.
Install the `rnfab` command first, as in the repo's `README.md`.

## Install the skills

1. Clone the repo. Skip this if the clone is already there for OpenCode:

   ```bash
   git clone https://github.com/RobotNerd/rnfab ~/.local/share/rnfab
   ```

2. Create the folder Codex reads your skills from:

   ```bash
   mkdir -p ~/.agents/skills
   ```

3. Link the whole `skills` folder into it. Don't link each skill on its own: the skills read
   `capabilities.md` from the folder above them.

   ```bash
   ln -sfn ~/.local/share/rnfab/skills ~/.agents/skills/rnfab
   ```

4. Check that Codex finds them. This prints the prompt input, with no sign-in and no model call:

   ```bash
   codex debug prompt-input | grep -oE 'rnfab:(draw|groom|plan|setup|work)' | sort -u
   ```

   A good result:

   ```text
   rnfab:draw
   rnfab:groom
   rnfab:plan
   rnfab:setup
   rnfab:work
   ```

## Add the MCP servers

1. Add the tables in `config.toml`, next to this file, to `~/.codex/config.toml`. Replace both
   URLs with your own.

2. Check that Codex lists `kaneo` and `outline`:

   ```bash
   codex mcp list
   ```

3. Sign in to Kaneo, in the browser the command opens:

   ```bash
   codex mcp login kaneo
   ```

4. Sign in to Outline:

   ```bash
   codex mcp login outline
   ```

## Allow network access

`rnfab` calls Kaneo, Outline, and the notification services over the network. Codex's
`workspace-write` sandbox blocks the network, so each call needs your approval. To run them
without asking, add this to `~/.codex/config.toml`. It gives every command in that sandbox
network access, not only `rnfab`:

```toml
[sandbox_workspace_write]
network_access = true
```

## Use a skill

Type `$` and the skill's name:

```text
$rnfab:work KEY-12 KEY-13
```

Codex lists skills to the model by name only, so name the skill instead of describing the work.

## Upgrade

```bash
git -C ~/.local/share/rnfab pull --ff-only
```

Then upgrade the `rnfab` command, and start a new session.
