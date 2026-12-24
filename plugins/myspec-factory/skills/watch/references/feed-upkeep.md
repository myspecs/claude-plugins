# Keeping the feed alive

Section numbers (`§4`) are the `watch` skill's.

A `Monitor` window lasts at most 30 minutes in practice (pass `timeout_ms: 3600000`; the harness caps it) and a token lasts its `ttl_seconds`; neither renews itself.

Quiet upkeep — none of these is a message to the user:
- **Expiry notice:** re-arm the same watch at once, with no other tool call unless the expiry is also the board tick. Reopen the feed with `?after=<last_seq>` (or `?after=0` while `last_seq` is null) so nothing is lost.
- **Close `1006`, or a socket that ends with no reason:** reconnect the same URL with `?after=<last_seq>` right away. Idle sockets drop every 15-25 minutes; it is not a token problem.
- **`stream.ready` after a reconnect that missed nothing:** record `last_seq` and carry on.

Token lifetime:
- Mint for the working session in front of you: 8 hours (`ttl_seconds: 28800`) while agents run, not the 24-hour default.
- Rotate when `expires_at` is less than one Monitor window (30 minutes) away, at the next re-arm, not at the last minute: mint, open the new feed, wait for its `stream.ready`, then revoke the old token.
- Revoke the token and stop every Monitor when nothing is in flight — a milestone gate reached, the run finished, or the factory idle waiting on the user with no agent working. Re-arming watches over an idle factory only costs turns. Mint a fresh token when work resumes.

Before asking the user a question that may wait a long time while agents are still working, check the token's `expires_at` and rotate first — a token that lapses while you wait leaves an unrecoverable gap. When a gap happens anyway, rotate and resync (`get_spec_file` on every bundle file) before relying on the task board. Update `last_seq` from every event frame, and resume with `?after=<last_seq>` after any reconnect.

A feed can also die with no notice reaching you: a `1006` drop the Monitor does not surface, a session restart (which stops every Monitor), or context compaction. Silence then looks exactly like a quiet project, and the URL cannot be retrieved again to reconnect. Check that the feed is alive:
- While the feed is open, after each of your own spec writes, expect its `spec_file.updated` frame within a minute. No frame means the feed is dead.
- While the feed is open, at every loop step (before integrating, sending an assignment, or asking the user), call `list_stream_tokens(resource_id: "<project_id>", mine_only: true, live_only: true)`. If the token's `last_connected_at` is older than your current Monitor's start, nothing is connected.
- After any "background tasks didn't finish before the previous session ended" notice, treat every feed and pull-request Monitor and every background post-merge watch as stopped.

A dead feed whose URL you no longer hold cannot be resumed. Mint a replacement with the same scope, open a Monitor on it, and wait for `stream.ready`. Then resync (`get_spec_file` on every bundle file), revoke the old token, and update the registry. When the remaining work needs no spec events (for example a last pull request watched through `gh`), revoke instead and say so.
