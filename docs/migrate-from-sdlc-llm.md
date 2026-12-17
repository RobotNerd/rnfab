# Migrate from sdlc-llm to rnfab

The plugin, its marketplace, and the per-repo config folder were renamed from `sdlc-llm` to `rnfab`.
Until a repo moves its config, the plugin falls back to `.sdlc/config.toml`. When both folders hold a config, `.rnfab/config.toml` wins.

Each later change that needs a migration step adds it to this guide.

## Rename the plugin and the config folder

1. Remove the old plugin:

   ```bash
   claude plugin uninstall sdlc-llm@sdlc-llm
   ```

2. Remove the old marketplace:

   ```bash
   claude plugin marketplace remove sdlc-llm
   ```

3. Add the marketplace again, so it loads under its new name:

   ```bash
   claude plugin marketplace add RobotNerd/sdlc-llm
   ```

4. Install the plugin under its new name:

   ```bash
   claude plugin install rnfab@rnfab --scope user
   ```

5. Re-enter the plugin options, which don't carry over:

   ```bash
   claude plugin configure rnfab@rnfab
   ```

6. In each repo that uses the plugin, move the config folder, scratch state included:

   ```bash
   git mv .sdlc .rnfab
   ```

7. In each repo, replace the ignore line `.sdlc/local/` in `.gitignore` with this one:

   ```text
   .rnfab/local/
   ```

8. If the repo's config sets `throwaway_test_dir` under `.sdlc/local/`, change it to `.rnfab/local/`.

9. Commit the move.
