#!/usr/bin/env node
// Layer 3 pipe adapter: remember `context` ContextPacket v1 (stdin) -> retcon CuratedCheckpoint v2 (stdout),
// or (`--to-context`) -> retcon's own ContextPacket shape for `mergeContextPackets` / `compile --from-context`.
// Neither tool knows the other; execution policy (thinking, write paths, invariants, baseline, primer)
// is supplied here by the caller. Node stdlib only; erasable TS (runs on Node >= 22.18).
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

export interface ContextInvariant {
  text: string;
  authority?: string;
}

/** Tolerant view of remember's ContextPacket v1: only fields read here; unknown fields ignored. */
export interface ContextPacketV1 {
  schema_version?: number;
  query?: { goal?: string; paths?: string[] };
  repo?: { root?: string; head?: string | null; branch?: string; dirty?: boolean };
  files?: Array<string | ContextFile>;
  repo_map?: { tree_paths?: string[]; symbols?: string[] };
  pitfalls?: Array<string | ContextPitfall>;
  invariants?: Array<string | ContextInvariant>;
  test_cmd?: string | null;
  budget?: { max_read_bytes?: number; max_single_file_bytes?: number };
}

export type Thinking = "off" | "low" | "high" | "max";

/** Pre-captured baseline run replayed by retcon's Turn 3 instead of re-running tests. */
export interface BaselineRecorded {
  command: string;
  content: string;
  isError?: boolean;
  exitCode?: number;
}

/** Caller-owned execution policy; remember never decides these. */
export interface Policy {
  goal?: string;
  thinking?: Thinking;
  writePaths?: string[];
  invariants?: string[];
  baseline?: string;
  baselineRecorded?: BaselineRecorded;
  /** Tail-trim cap for `baselineRecorded.content` (UTF-8 bytes; default 16_000, max 64_000). */
  maxBaselineBytes?: number;
  noBaseline?: boolean;
  maxReadBytes?: number;
  maxSingleFileBytes?: number;
  /** retcon CheckpointPrimer (diagnosis, hypotheses, decisions, edit_plan, dead_ends); passed through. */
  primer?: Record<string, unknown>;
}

export type FileSpec = string | { path: string; offset?: number; limit?: number; symbols?: string[] };

const THINKING_LEVELS = new Set(["off", "low", "high", "max"]);
const HEX_SHA = /^[0-9a-f]{7,40}$/;
export const DEFAULT_BASELINE_BYTES = 16_000;
export const MAX_BASELINE_BYTES = 64_000; // retcon MAX_BASELINE_RECORDED_BYTES

export const posInt = (v: unknown): number | undefined => {
  const n = typeof v === "string" && v.trim() ? Number(v) : v;
  return typeof n === "number" && Number.isInteger(n) && n >= 1 ? n : undefined;
};

const nonEmptyStrings = (xs: unknown): string[] =>
  Array.isArray(xs) ? [...new Set(xs.map((x) => (typeof x === "string" ? x.trim() : "")).filter(Boolean))] : [];

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);

/**
 * Keep the last `maxBytes` UTF-8 bytes (failures sit at the end) behind a `[… N earlier bytes omitted]`
 * line counted inside the cap. Never splits a code point. Mirrors retcon's `trimBaselineTail`.
 */
export function trimBaselineTail(content: string, maxBytes = DEFAULT_BASELINE_BYTES): string {
  if (!Number.isInteger(maxBytes) || maxBytes <= 0) throw new Error("maxBaselineBytes must be a positive integer");
  const buf = Buffer.from(content, "utf8");
  if (buf.length <= maxBytes) return content;
  const note = (n: number) => `[… ${n} earlier bytes omitted]\n`;
  const banner = Buffer.byteLength(note(buf.length));
  let start = buf.length - (banner >= maxBytes ? maxBytes : maxBytes - banner);
  while (start < buf.length && (buf[start] & 0xc0) === 0x80) start++;
  const tail = buf.subarray(start).toString("utf8");
  return banner >= maxBytes ? tail : note(start) + tail;
}

/** Uniform files[] -> retcon FileSpec[] (whole path, or one `{offset, limit}` slice per range) + target paths. */
export function toFileSpecs(items: ContextPacketV1["files"] = []): { files: FileSpec[]; targetPaths: string[] } {
  const files: FileSpec[] = [];
  const targetPaths: string[] = [];
  for (const item of items) {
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
  return { files, targetPaths };
}

function checkRecorded(raw: unknown): BaselineRecorded {
  if (!isObj(raw) || typeof raw.command !== "string" || !raw.command.trim() || typeof raw.content !== "string") {
    throw new Error("Invalid baseline recorded (expected {command, content, isError?, exitCode?})");
  }
  if (raw.isError !== undefined && typeof raw.isError !== "boolean") throw new Error("Invalid baseline recorded isError");
  if (raw.exitCode !== undefined && !Number.isInteger(raw.exitCode)) throw new Error("Invalid baseline recorded exitCode");
  return {
    command: raw.command.trim(),
    content: raw.content,
    ...(raw.isError !== undefined ? { isError: raw.isError as boolean } : {}),
    ...(raw.exitCode !== undefined ? { exitCode: raw.exitCode as number } : {}),
  };
}

/** Shared normalization behind both output shapes. */
function normalize(ctx: ContextPacketV1, policy: Policy) {
  const thinking = policy.thinking ?? "low";
  if (!THINKING_LEVELS.has(thinking)) throw new Error(`Invalid thinking ${thinking} (expected off|low|high|max)`);
  const goal = (policy.goal ?? ctx.query?.goal ?? "").trim();
  if (!goal) throw new Error("Missing goal (not in context JSON and no --goal passed)");
  if (policy.baselineRecorded && policy.baseline?.trim()) {
    throw new Error("Specify either a baseline command or a recorded baseline, not both");
  }
  const maxBaselineBytes = policy.maxBaselineBytes ?? DEFAULT_BASELINE_BYTES;
  if (posInt(maxBaselineBytes) === undefined || maxBaselineBytes > MAX_BASELINE_BYTES) {
    throw new Error(`Invalid max baseline bytes ${maxBaselineBytes} (expected 1-${MAX_BASELINE_BYTES})`);
  }

  const { files, targetPaths } = toFileSpecs(ctx.files);
  const targets = nonEmptyStrings([...(ctx.query?.paths ?? []), ...targetPaths]);
  const writePaths = nonEmptyStrings(policy.writePaths);
  const invariants = nonEmptyStrings([
    ...(ctx.invariants ?? []).map((i) =>
      typeof i === "string" ? i : i && (i.authority === undefined || i.authority === "human") ? i.text : "",
    ),
    ...(policy.invariants ?? []),
  ]);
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

  // Baseline: recorded wins (never both); --no-baseline drops the command only.
  const recorded = policy.baselineRecorded ? checkRecorded(policy.baselineRecorded) : undefined;
  const baselineRecorded = recorded ? { ...recorded, content: trimBaselineTail(recorded.content, maxBaselineBytes) } : undefined;
  const baselineCmd =
    baselineRecorded || policy.noBaseline
      ? undefined
      : policy.baseline?.trim() || (typeof ctx.test_cmd === "string" ? ctx.test_cmd.trim() : "") || undefined;

  const maxReadBytes = posInt(policy.maxReadBytes) ?? posInt(ctx.budget?.max_read_bytes);
  const maxSingleFileBytes = posInt(policy.maxSingleFileBytes) ?? posInt(ctx.budget?.max_single_file_bytes);
  return {
    thinking, goal, files, targets, writePaths, invariants, pitfalls, repoMap,
    repo: repo && Object.keys(repo).length ? repo : undefined,
    baselineCmd, baselineRecorded, maxReadBytes, maxSingleFileBytes,
  };
}

/** Pure mapping to CuratedCheckpoint v2, importable in-process (e.g. by pi-worq) without the CLI pipe. */
export function contextToCheckpoint(ctx: ContextPacketV1, policy: Policy = {}): Record<string, unknown> {
  const n = normalize(ctx, policy);
  const options = {
    ...(n.maxReadBytes !== undefined ? { maxReadBytes: n.maxReadBytes } : {}),
    ...(n.maxSingleFileBytes !== undefined ? { maxSingleFileBytes: n.maxSingleFileBytes } : {}),
  };
  const branchLine = n.repo?.branch
    ? `- Branch: ${n.repo.branch}${n.repo.head ? ` @ ${n.repo.head.slice(0, 10)}` : ""}${n.repo.dirty ? " (dirty)" : ""}`
    : undefined;
  const baselineLabel = n.baselineRecorded?.command ?? n.baselineCmd;

  return {
    schema_version: 2,
    ...(n.repo ? { repo: n.repo } : {}),
    task: {
      goal: n.goal,
      ...(n.targets.length ? { targets: n.targets } : {}),
      ...(n.writePaths.length ? { write_paths: n.writePaths } : {}),
    },
    recommended_thinking: n.thinking,
    files: n.files,
    ...(n.repoMap ? { repo_map: n.repoMap } : {}),
    ...(policy.primer ? { primer: policy.primer } : {}),
    ...(n.baselineCmd ? { baseline_cmd: n.baselineCmd } : {}),
    ...(n.baselineRecorded ? { baseline_recorded: n.baselineRecorded } : {}),
    ...(n.invariants.length ? { verified_invariants: n.invariants } : {}),
    ...(n.pitfalls.length ? { verified_pitfalls: n.pitfalls } : {}),
    // File-read accounting is left to retcon's post-budget manifest in the closing anchor.
    closing_anchor: {
      say: [
        "Context loaded.",
        ...(branchLine ? [branchLine] : []),
        ...(n.pitfalls.length ? [`- Verified pitfalls: ${n.pitfalls.length}`] : []),
        ...(baselineLabel ? [`- Baseline: \`${baselineLabel}\``] : []),
        "",
        `Task: ${n.goal}`,
        "Next: implement and verify.",
      ].join("\n"),
    },
    ...(Object.keys(options).length ? { options } : {}),
  };
}

/** Mapping to retcon's ContextPacket (input of `mergeContextPackets` / `compile --from-context`). */
export function toRetconContext(ctx: ContextPacketV1, policy: Policy = {}): Record<string, unknown> {
  const n = normalize(ctx, policy);
  return {
    goal: n.goal,
    ...(n.repo ? { repo: n.repo } : {}),
    files: n.files,
    ...(n.targets.length ? { targets: n.targets } : {}),
    ...(n.writePaths.length ? { write_paths: n.writePaths } : {}),
    ...(n.repoMap ? { repo_map: n.repoMap } : {}),
    ...(n.pitfalls.length ? { pitfalls: n.pitfalls } : {}),
    ...(n.invariants.length ? { invariants: n.invariants } : {}),
    ...(n.baselineCmd ? { baseline_cmd: n.baselineCmd } : {}),
    ...(n.baselineRecorded ? { baseline_recorded: n.baselineRecorded } : {}),
  };
}

const readJson = (file: string, what: string): unknown => {
  try {
    return JSON.parse(readFileSync(file, "utf8"));
  } catch (error) {
    throw new Error(`Cannot read ${what} ${file}: ${(error as Error).message}`);
  }
};

export function main(argv: string[] = process.argv.slice(2)): void {
  const { values } = parseArgs({
    args: argv,
    options: {
      goal: { type: "string" },
      thinking: { type: "string", default: "low" },
      "write-path": { type: "string", multiple: true, default: [] },
      invariant: { type: "string", multiple: true, default: [] },
      baseline: { type: "string" },
      "baseline-recorded": { type: "string" },
      "max-baseline-bytes": { type: "string" },
      "no-baseline": { type: "boolean", default: false },
      "max-read-bytes": { type: "string" },
      "max-single-file-bytes": { type: "string" },
      primer: { type: "string" },
      "to-context": { type: "boolean", default: false },
    },
  });
  if (process.stdin.isTTY) throw new Error("Pipe `remember context` JSON on stdin");
  const ctx = JSON.parse(readFileSync(0, "utf8")) as ContextPacketV1;
  const maxBaseline = values["max-baseline-bytes"];
  if (maxBaseline !== undefined && posInt(maxBaseline) === undefined) {
    throw new Error(`Invalid max baseline bytes ${maxBaseline}`);
  }
  const primer = values.primer ? readJson(values.primer, "primer") : undefined;
  if (primer !== undefined && !isObj(primer)) throw new Error("Primer must be a JSON object");
  const policy: Policy = {
    goal: values.goal,
    thinking: values.thinking as Thinking,
    writePaths: values["write-path"],
    invariants: values.invariant,
    baseline: values.baseline,
    baselineRecorded: values["baseline-recorded"]
      ? (readJson(values["baseline-recorded"], "baseline recorded") as BaselineRecorded)
      : undefined,
    maxBaselineBytes: posInt(maxBaseline),
    noBaseline: values["no-baseline"],
    maxReadBytes: posInt(values["max-read-bytes"]),
    maxSingleFileBytes: posInt(values["max-single-file-bytes"]),
    primer,
  };
  const out = values["to-context"] ? toRetconContext(ctx, policy) : contextToCheckpoint(ctx, policy);
  process.stdout.write(`${JSON.stringify(out, null, 2)}\n`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    main();
  } catch (error) {
    process.stderr.write(`remember-to-retcon: ${(error as Error).message}\n`);
    process.exit(2);
  }
}
