#!/usr/bin/env node
// Layer 3 pipe adapter: remember `context` ContextPacket v1 (stdin) -> retcon CuratedCheckpoint v2 (stdout).
// Neither tool knows the other; execution policy (thinking, write paths, invariants, prompt style,
// closing anchor) is supplied here by the caller. Node stdlib only; erasable TS (runs on Node >= 22.18).
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

export interface ContextRange {
  offset?: number;
  limit?: number;
  symbols?: string[];
}

export interface ContextFile {
  path: string;
  reason?: string;
  bytes?: number;
  ranges?: ContextRange[];
}

export interface ContextPitfall {
  text: string;
  verified?: boolean;
}

/** Tolerant view of remember's ContextPacket v1: only fields read here; unknown fields ignored. */
export interface ContextPacketV1 {
  schema_version?: number;
  query?: { goal?: string; paths?: string[] };
  repo?: { root?: string; head?: string | null; branch?: string; dirty?: boolean };
  files?: Array<string | ContextFile>;
  repo_map?: { tree_paths?: string[]; symbols?: string[] };
  pitfalls?: Array<string | ContextPitfall>;
  test_cmd?: string | null;
  budget?: { max_read_bytes?: number; max_single_file_bytes?: number };
}

export type Thinking = "off" | "low" | "high" | "max";
export type PromptStyle = "plain" | "contract" | "prose";

/** Caller-owned execution policy; remember never decides these. */
export interface Policy {
  goal?: string;
  thinking?: Thinking;
  promptStyle?: PromptStyle;
  writePaths?: string[];
  invariants?: string[];
  baseline?: string;
  noBaseline?: boolean;
  maxReadBytes?: number;
  maxSingleFileBytes?: number;
}

export type FileSpec = string | { path: string; offset?: number; limit?: number; symbols?: string[] };

const THINKING_LEVELS = new Set(["off", "low", "high", "max"]);
const PROMPT_STYLES = new Set(["plain", "contract", "prose"]);
const HEX_SHA = /^[0-9a-f]{7,40}$/;

export const posInt = (v: unknown): number | undefined => {
  const n = typeof v === "string" && v.trim() ? Number(v) : v;
  return typeof n === "number" && Number.isInteger(n) && n >= 1 ? n : undefined;
};

const nonEmptyStrings = (xs: unknown): string[] =>
  Array.isArray(xs) ? [...new Set(xs.map((x) => (typeof x === "string" ? x.trim() : "")).filter(Boolean))] : [];

/** Pure mapping, importable in-process (e.g. by pi-worq) without the CLI pipe. */
export function contextToCheckpoint(ctx: ContextPacketV1, policy: Policy = {}): Record<string, unknown> {
  const thinking = policy.thinking ?? "low";
  if (!THINKING_LEVELS.has(thinking)) throw new Error(`Invalid thinking ${thinking} (expected off|low|high|max)`);
  if (policy.promptStyle && !PROMPT_STYLES.has(policy.promptStyle)) {
    throw new Error(`Invalid prompt style ${policy.promptStyle} (expected plain|contract|prose)`);
  }
  const goal = (policy.goal ?? ctx.query?.goal ?? "").trim();
  if (!goal) throw new Error("Missing goal (not in context JSON and no --goal passed)");

  // Uniform files[] -> retcon FileSpec[]: whole path, or one line-range slice per range.
  const files: FileSpec[] = [];
  const targetPaths: string[] = [];
  for (const item of ctx.files ?? []) {
    if (typeof item === "string") {
      if (item.trim()) files.push(item.trim());
      continue;
    }
    const path = typeof item?.path === "string" ? item.path.trim() : "";
    if (!path) continue;
    if (item.reason === "target") targetPaths.push(path);
    const ranges = (item.ranges ?? []).filter((r) => posInt(r?.offset) || posInt(r?.limit));
    if (!ranges.length) {
      files.push(path);
      continue;
    }
    for (const r of ranges) {
      const offset = posInt(r.offset);
      const limit = posInt(r.limit);
      const symbols = nonEmptyStrings(r.symbols);
      files.push({
        path,
        ...(offset !== undefined ? { offset } : {}),
        ...(limit !== undefined ? { limit } : {}),
        ...(symbols.length ? { symbols } : {}),
      });
    }
  }

  const targets = nonEmptyStrings([...(ctx.query?.paths ?? []), ...targetPaths]);
  const writePaths = nonEmptyStrings(policy.writePaths);
  const invariants = nonEmptyStrings(policy.invariants);
  const pitfalls = nonEmptyStrings(
    (ctx.pitfalls ?? []).map((p) => (typeof p === "string" ? p : p && p.verified !== false ? p.text : "")),
  );

  const mapSymbols = nonEmptyStrings(ctx.repo_map?.symbols);
  const mapTrees = nonEmptyStrings(ctx.repo_map?.tree_paths);
  const repoMap =
    mapSymbols.length || mapTrees.length
      ? { ...(mapSymbols.length ? { symbols: mapSymbols } : {}), ...(mapTrees.length ? { tree_paths: mapTrees } : {}) }
      : undefined;

  const head = typeof ctx.repo?.head === "string" ? ctx.repo.head.trim().toLowerCase() : undefined;
  const repo = ctx.repo
    ? {
        ...(ctx.repo.root?.trim() ? { root: ctx.repo.root.trim() } : {}),
        ...(head && HEX_SHA.test(head) ? { head } : {}),
        ...(typeof ctx.repo.branch === "string" && ctx.repo.branch ? { branch: ctx.repo.branch } : {}),
        ...(typeof ctx.repo.dirty === "boolean" ? { dirty: ctx.repo.dirty } : {}),
      }
    : undefined;

  const baselineCmd = policy.noBaseline
    ? undefined
    : policy.baseline?.trim() || (typeof ctx.test_cmd === "string" ? ctx.test_cmd.trim() : "") || undefined;

  const maxReadBytes = posInt(policy.maxReadBytes) ?? posInt(ctx.budget?.max_read_bytes);
  const maxSingleFileBytes = posInt(policy.maxSingleFileBytes) ?? posInt(ctx.budget?.max_single_file_bytes);
  const options = {
    ...(maxReadBytes !== undefined ? { maxReadBytes } : {}),
    ...(maxSingleFileBytes !== undefined ? { maxSingleFileBytes } : {}),
    ...(policy.promptStyle ? { prompt_style: policy.promptStyle } : {}),
  };

  const loaded = [...new Set(files.map((f) => (typeof f === "string" ? f : f.path)))];
  const branchLine = repo?.branch
    ? `- Branch: ${repo.branch}${repo.head ? ` @ ${repo.head.slice(0, 10)}` : ""}${repo.dirty ? " (dirty)" : ""}`
    : undefined;

  return {
    schema_version: 2,
    ...(repo && Object.keys(repo).length ? { repo } : {}),
    task: {
      goal,
      ...(targets.length ? { targets } : {}),
      ...(writePaths.length ? { write_paths: writePaths } : {}),
    },
    recommended_thinking: thinking,
    files,
    ...(repoMap ? { repo_map: repoMap } : {}),
    ...(baselineCmd ? { baseline_cmd: baselineCmd } : {}),
    ...(invariants.length ? { verified_invariants: invariants } : {}),
    ...(pitfalls.length ? { verified_pitfalls: pitfalls } : {}),
    closing_anchor: {
      say: [
        "Context loaded.",
        ...(branchLine ? [branchLine] : []),
        `- Files read: ${loaded.join(", ") || "(none)"}`,
        ...(baselineCmd ? [`- Baseline: \`${baselineCmd}\``] : []),
        "",
        `Task: ${goal}`,
        "Next: implement and verify.",
      ].join("\n"),
    },
    ...(Object.keys(options).length ? { options } : {}),
  };
}

export function main(argv: string[] = process.argv.slice(2)): void {
  const { values } = parseArgs({
    args: argv,
    options: {
      goal: { type: "string" },
      thinking: { type: "string", default: "low" },
      "prompt-style": { type: "string" },
      "write-path": { type: "string", multiple: true, default: [] },
      invariant: { type: "string", multiple: true, default: [] },
      baseline: { type: "string" },
      "no-baseline": { type: "boolean", default: false },
      "max-read-bytes": { type: "string" },
      "max-single-file-bytes": { type: "string" },
    },
  });
  if (process.stdin.isTTY) throw new Error("Pipe `remember context` JSON on stdin");
  const ctx = JSON.parse(readFileSync(0, "utf8")) as ContextPacketV1;
  const cp = contextToCheckpoint(ctx, {
    goal: values.goal,
    thinking: values.thinking as Thinking,
    promptStyle: values["prompt-style"] as PromptStyle | undefined,
    writePaths: values["write-path"],
    invariants: values.invariant,
    baseline: values.baseline,
    noBaseline: values["no-baseline"],
    maxReadBytes: posInt(values["max-read-bytes"]),
    maxSingleFileBytes: posInt(values["max-single-file-bytes"]),
  });
  process.stdout.write(`${JSON.stringify(cp, null, 2)}\n`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    main();
  } catch (error) {
    process.stderr.write(`remember-to-retcon: ${(error as Error).message}\n`);
    process.exit(2);
  }
}
