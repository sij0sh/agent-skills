// Pi extension: on startup, mirror this package's skills into ~/.agents/skills and ~/.claude/skills
// and keep the Claude Code SessionStart hook pointed at this package's sync.mjs.
// Deliberately no "skills" in package.json: Pi already loads ~/.agents/skills (avoids duplicates).
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { ensureClaudeHook, syncSkills } from "./sync.mjs";

export default function agentSkillsSync(pi: ExtensionAPI): void {
  pi.on("session_start", (event, ctx) => {
    if (event.reason !== "startup") return;
    try {
      const { updated, removed } = syncSkills(["agents", "claude"]);
      ensureClaudeHook();
      if (updated.length > 0 || removed.length > 0) {
        ctx.ui.notify(
          `agent-skills: synced (${updated.length} updated, ${removed.length} removed). Run /reload to activate.`,
          "info",
        );
      }
    } catch (err) {
      ctx.ui.notify(`agent-skills: sync failed: ${(err as Error).message}`, "error");
    }
  });
}
