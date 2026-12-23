# Verifying a setup

Setup is finished when every item below passes. When a check fails, fix it and rerun it, and continue only when it passes. A check that already fails on the repo's existing code is the exception: report it in the pull request, and don't block setup.

1. Doctor reports no problems:

   ```bash
   rnfab doctor
   ```

   It exits 0 and prints `"ok": true`.

2. Run each of the config's `test_command`, `lint_command`, and `format_command` that isn't empty, alone. An empty one is valid: skip it. Each passes when it exits 0.
3. Read the Outline collection through its MCP server, and see that its spec folder is there.
4. Read the `[notify]` section of `.rnfab/config.toml`, then ask whether the developer wants notifications. Edit the file yourself, since `setup files` doesn't take notification settings, and change only what the answer needs:
   - **Yes:** set `enabled = true`. Keep every `[[notify.channels]]` table as it is. Add one only for a `role` (`primary` or `failover`) the config lacks, with a `type` (`discord` or `telegram`). The developer adds the secrets to `.env`: `DISCORD_WEBHOOK_URL`, or `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
   - **No:** set `enabled = false`. Leave the channel tables and `stop_hook`.
5. Send the test message:

   ```bash
   rnfab notify --test
   ```

   With notifications on, it prints `{"results": [...]}` with each channel `sent`, and exits 0. Ask the developer to confirm each channel's arrival. With notifications off, it prints `"reason": "notifications are off"` with no results: no confirmation is needed.
