import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const SYNC = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "sync.mjs");
const MANIFEST = ".agent-skills-manifest.json";

function run(home, ...args) {
  return execFileSync(process.execPath, [SYNC, ...args], {
    env: { ...process.env, HOME: home, USERPROFILE: home },
    encoding: "utf8",
  });
}

function freshHome() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "agent-skills-sync-"));
}

const skillsDir = (home, t) => path.join(home, t === "claude" ? ".claude" : ".agents", "skills");
const readManifest = (dir) => JSON.parse(fs.readFileSync(path.join(dir, MANIFEST), "utf8"));

test("copies every skill, then no-ops on unchanged fingerprint", () => {
  const home = freshHome();
  assert.match(run(home), /Synced/);
  for (const t of ["agents", "claude"]) {
    const m = readManifest(skillsDir(home, t));
    assert.ok(m.skills.includes("foundation"));
    for (const s of m.skills) assert.ok(fs.existsSync(path.join(skillsDir(home, t), s, "SKILL.md")));
    assert.ok(!fs.lstatSync(path.join(skillsDir(home, t), "foundation")).isSymbolicLink());
  }
  assert.equal(run(home), "");
});

test("fingerprint change wipes stale files, prunes removed skills, keeps unrelated", () => {
  const home = freshHome();
  run(home, "--target", "agents");
  const dir = skillsDir(home, "agents");
  fs.writeFileSync(path.join(dir, "foundation", "stale.txt"), "x");
  fs.mkdirSync(path.join(dir, "gone-skill"));
  fs.mkdirSync(path.join(dir, "third-party"));
  const m = readManifest(dir);
  fs.writeFileSync(
    path.join(dir, MANIFEST),
    JSON.stringify({ fingerprint: "old", skills: [...m.skills, "gone-skill", "../escape"] }),
  );
  assert.match(run(home, "--target", "agents"), /1 removed/);
  assert.ok(!fs.existsSync(path.join(dir, "foundation", "stale.txt")));
  assert.ok(!fs.existsSync(path.join(dir, "gone-skill")));
  assert.ok(fs.existsSync(path.join(dir, "third-party")));
});

test("replaces a pre-existing symlink without touching its target", () => {
  const home = freshHome();
  const dir = skillsDir(home, "agents");
  const external = fs.mkdtempSync(path.join(os.tmpdir(), "agent-skills-ext-"));
  fs.writeFileSync(path.join(external, "keep.txt"), "keep");
  fs.mkdirSync(dir, { recursive: true });
  fs.symlinkSync(external, path.join(dir, "foundation"), "junction");
  run(home, "--target", "agents");
  assert.ok(!fs.lstatSync(path.join(dir, "foundation")).isSymbolicLink());
  assert.ok(fs.existsSync(path.join(external, "keep.txt")));
});

test("Claude hook install is idempotent and uninstall cleans up", () => {
  const home = freshHome();
  const settingsPath = path.join(home, ".claude", "settings.json");
  fs.mkdirSync(path.dirname(settingsPath), { recursive: true });
  const other = { hooks: [{ type: "command", command: "echo other" }] };
  fs.writeFileSync(settingsPath, JSON.stringify({ model: "x", hooks: { SessionStart: [other] } }));
  run(home, "--install");
  run(home, "--install");
  let s = JSON.parse(fs.readFileSync(settingsPath, "utf8"));
  assert.equal(s.model, "x");
  assert.equal(s.hooks.SessionStart.length, 2);
  assert.match(s.hooks.SessionStart[1].hooks[0].command, /sync\.mjs" --target claude$/);

  run(home, "--uninstall");
  s = JSON.parse(fs.readFileSync(settingsPath, "utf8"));
  assert.deepEqual(s.hooks.SessionStart, [other]);
  for (const t of ["agents", "claude"]) {
    assert.deepEqual(fs.readdirSync(skillsDir(home, t)), []);
  }
});
