#!/usr/bin/env node
// Manifest-tracked mirror of this repo's skills into ~/.agents/skills (Pi, Antigravity) and
// ~/.claude/skills (Claude Code). Fast no-op when the package fingerprint is unchanged; otherwise
// each managed skill is wiped and recopied, and skills dropped from the repo are pruned.
// Unrelated skills in the target dirs are never touched. Node stdlib only, no network.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SCRIPT_PATH = fileURLToPath(import.meta.url);
const REPO_ROOT = path.resolve(path.dirname(SCRIPT_PATH), "..");
export const MANIFEST_NAME = ".agent-skills-manifest.json";
const SKIP_NAMES = new Set([
  ".git", ".agents", "__pycache__", ".pytest_cache", ".ruff_cache",
  ".mypy_cache", "node_modules", ".DS_Store",
]);

export function targetDirs() {
  const home = os.homedir();
  return {
    agents: path.join(home, ".agents", "skills"),
    claude: path.join(home, ".claude", "skills"),
  };
}

function readText(filePath) {
  try {
    return fs.readFileSync(filePath, "utf8").trim();
  } catch {
    return "";
  }
}

function readGitHead() {
  const gitDir = path.join(REPO_ROOT, ".git");
  const head = readText(path.join(gitDir, "HEAD"));
  if (!head.startsWith("ref:")) return head;
  const ref = head.slice(4).trim();
  const direct = readText(path.join(gitDir, ref));
  if (direct) return direct;
  const line = readText(path.join(gitDir, "packed-refs"))
    .split(/\r?\n/)
    .find((l) => l.endsWith(` ${ref}`));
  return line ? line.split(/\s+/)[0] : ref;
}

export function discoverSkills() {
  return fs
    .readdirSync(REPO_ROOT, { withFileTypes: true })
    .filter((d) => d.isDirectory() && !SKIP_NAMES.has(d.name))
    .filter((d) => fs.existsSync(path.join(REPO_ROOT, d.name, "SKILL.md")))
    .map((d) => d.name)
    .sort();
}

function computeFingerprint(skills) {
  let pkgVersion = "";
  try {
    pkgVersion = JSON.parse(readText(path.join(REPO_ROOT, "package.json"))).version || "";
  } catch {}
  const skillVersions = skills.map((s) => `${s}@${readText(path.join(REPO_ROOT, s, "VERSION"))}`);
  return [pkgVersion, readGitHead(), ...skillVersions].join("|");
}

function copyFilter(src) {
  const base = path.basename(src);
  return !SKIP_NAMES.has(base) && !base.endsWith(".pyc");
}

function readManifest(manifestPath) {
  try {
    const m = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
    return { fingerprint: String(m.fingerprint || ""), skills: Array.isArray(m.skills) ? m.skills : [] };
  } catch {
    return { fingerprint: "", skills: [] };
  }
}

// Only prune plain names: a tampered manifest must never reach outside the target dir.
const isSafeName = (n) => typeof n === "string" && n !== "" && n !== "." && n !== ".." && !/[\\/]/.test(n);

export function syncSkills(targetNames = ["agents", "claude"], { force = false } = {}) {
  const skills = discoverSkills();
  const fingerprint = computeFingerprint(skills);
  const dirs = targetDirs();
  const updated = [];
  const removed = [];

  for (const name of targetNames) {
    const dir = dirs[name];
    if (!dir) throw new Error(`unknown target: ${name}`);
    fs.mkdirSync(dir, { recursive: true });

    const manifestPath = path.join(dir, MANIFEST_NAME);
    const prev = readManifest(manifestPath);
    const allPresent = skills.every((s) => fs.existsSync(path.join(dir, s, "SKILL.md")));
    if (!force && prev.fingerprint === fingerprint && allPresent) continue;

    const current = new Set(skills);
    for (const old of prev.skills) {
      if (isSafeName(old) && !current.has(old)) {
        fs.rmSync(path.join(dir, old), { recursive: true, force: true });
        removed.push(`${name}:${old}`);
      }
    }

    // rmSync removes dirs, symlinks, and Windows junctions without following them.
    for (const skill of skills) {
      const dst = path.join(dir, skill);
      fs.rmSync(dst, { recursive: true, force: true });
      fs.cpSync(path.join(REPO_ROOT, skill), dst, { recursive: true, filter: copyFilter });
      updated.push(`${name}:${skill}`);
    }

    fs.writeFileSync(manifestPath, `${JSON.stringify({ fingerprint, skills }, null, 2)}\n`);
  }

  return { updated, removed };
}

// Matches this hook from any install path (Pi git dir, local clone, Windows backslashes).
const OUR_HOOK_RE = /hooks[\\/]+sync\.mjs\\?" --target claude/;
const isOurHook = (entry) => OUR_HOOK_RE.test(JSON.stringify(entry));

export function ensureClaudeHook() {
  const settingsPath = path.join(os.homedir(), ".claude", "settings.json");
  let settings = {};
  if (fs.existsSync(settingsPath)) {
    // Never clobber a settings file we cannot parse.
    settings = JSON.parse(fs.readFileSync(settingsPath, "utf8"));
  }
  const command = `node "${SCRIPT_PATH}" --target claude`;
  settings.hooks ??= {};
  const list = Array.isArray(settings.hooks.SessionStart) ? settings.hooks.SessionStart : [];
  const next = [...list.filter((e) => !isOurHook(e)), { hooks: [{ type: "command", command }] }];
  if (JSON.stringify(list) === JSON.stringify(next)) return false;
  settings.hooks.SessionStart = next;
  fs.mkdirSync(path.dirname(settingsPath), { recursive: true });
  fs.writeFileSync(settingsPath, `${JSON.stringify(settings, null, 2)}\n`);
  return true;
}

export function removeClaudeHook() {
  const settingsPath = path.join(os.homedir(), ".claude", "settings.json");
  if (!fs.existsSync(settingsPath)) return false;
  const settings = JSON.parse(fs.readFileSync(settingsPath, "utf8"));
  const list = settings.hooks?.SessionStart;
  if (!Array.isArray(list) || !list.some(isOurHook)) return false;
  settings.hooks.SessionStart = list.filter((e) => !isOurHook(e));
  fs.writeFileSync(settingsPath, `${JSON.stringify(settings, null, 2)}\n`);
  return true;
}

export function uninstall(targetNames = ["agents", "claude"]) {
  const dirs = targetDirs();
  const removed = [];
  for (const name of targetNames) {
    const dir = dirs[name];
    if (!dir) continue;
    const manifestPath = path.join(dir, MANIFEST_NAME);
    for (const skill of readManifest(manifestPath).skills.filter(isSafeName)) {
      fs.rmSync(path.join(dir, skill), { recursive: true, force: true });
      removed.push(`${name}:${skill}`);
    }
    fs.rmSync(manifestPath, { force: true });
  }
  removeClaudeHook();
  return removed;
}

if (process.argv[1] && path.resolve(process.argv[1]) === SCRIPT_PATH) {
  const argv = process.argv.slice(2);
  const idx = argv.indexOf("--target");
  const targets = idx !== -1 && argv[idx + 1] ? [argv[idx + 1]] : ["agents", "claude"];
  if (argv.includes("--uninstall")) {
    const removed = uninstall(targets);
    console.log(`[agent-skills] Removed ${removed.length} skill copies and the Claude hook.`);
  } else {
    const { updated, removed } = syncSkills(targets, { force: argv.includes("--force") });
    if (argv.includes("--install")) ensureClaudeHook();
    if (updated.length || removed.length) {
      console.log(`[agent-skills] Synced (${updated.length} updated, ${removed.length} removed). Restart to load changes.`);
    }
  }
}
