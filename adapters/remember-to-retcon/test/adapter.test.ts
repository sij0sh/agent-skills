import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { contextToCheckpoint, toRetconContext, trimBaselineTail } from "../remember-to-retcon.ts";

const SCRIPT = fileURLToPath(new URL("../remember-to-retcon.ts", import.meta.url));

const PACKET = {
  schema_version: 1,
  query: { goal: "Fix promo cache mutation", paths: ["src/discounts.ts"] },
  repo: { root: "/r", head: "A49DD24", branch: "main", dirty: true },
  files: [
    { path: "src/discounts.ts", reason: "target", bytes: 4120 },
    {
      path: "src/pricing.ts",
      reason: "ranked",
      bytes: 24800,
      ranges: [{ offset: 140, limit: 72, symbols: ["applyPromo"] }, { offset: 0, limit: 0 }],
    },
  ],
  repo_map: { tree_paths: ["src"], symbols: [] },
  pitfalls: [
    { text: "Promo cache mutates shared defaults", paths: ["src/discounts.ts"], verified: true },
    { text: "unverified", verified: false },
  ],
  test_cmd: "npm test",
  budget: { max_read_bytes: 48000, max_single_file_bytes: 14000, used_bytes: 9000 },
  future_field: { ignored: true },
};

test("maps ContextPacket v1 to CuratedCheckpoint v2", () => {
  const cp = contextToCheckpoint(PACKET) as Record<string, any>;
  assert.equal(cp.schema_version, 2);
  assert.equal(cp.recommended_thinking, "low");
  assert.deepEqual(cp.repo, { root: "/r", head: "a49dd24", branch: "main", dirty: true });
  assert.deepEqual(cp.task, { goal: "Fix promo cache mutation", targets: ["src/discounts.ts"] });
  assert.deepEqual(cp.files, [
    "src/discounts.ts",
    { path: "src/pricing.ts", offset: 140, limit: 72, symbols: ["applyPromo"] },
  ]);
  assert.deepEqual(cp.repo_map, { tree_paths: ["src"] });
  assert.deepEqual(cp.verified_pitfalls, ["Promo cache mutates shared defaults"]);
  assert.equal(cp.baseline_cmd, "npm test");
  assert.deepEqual(cp.options, { maxReadBytes: 48000, maxSingleFileBytes: 14000 });
  assert.match(cp.closing_anchor.say, /Branch: main @ a49dd24 \(dirty\)/);
  assert.match(cp.closing_anchor.say, /Verified pitfalls: 1/);
  assert.match(cp.closing_anchor.say, /Baseline: `npm test`/);
  assert.doesNotMatch(cp.closing_anchor.say, /Files read/);
  assert.equal("future_field" in cp, false);
});

test("policy overrides packet defaults", () => {
  const cp = contextToCheckpoint(PACKET, {
    goal: "Other goal",
    thinking: "high",
    writePaths: ["src/discounts.ts", " "],
    invariants: ["Never mutate defaults"],
    noBaseline: true,
    maxReadBytes: 32000,
  }) as Record<string, any>;
  assert.equal(cp.task.goal, "Other goal");
  assert.deepEqual(cp.task.write_paths, ["src/discounts.ts"]);
  assert.equal(cp.recommended_thinking, "high");
  assert.deepEqual(cp.verified_invariants, ["Never mutate defaults"]);
  assert.equal("baseline_cmd" in cp, false);
  assert.deepEqual(cp.options, { maxReadBytes: 32000, maxSingleFileBytes: 14000 });
});

test("minimal packet omits optional blocks", () => {
  const cp = contextToCheckpoint({ query: { goal: "g" }, files: [] }) as Record<string, any>;
  assert.deepEqual(Object.keys(cp).sort(), ["closing_anchor", "files", "recommended_thinking", "schema_version", "task"]);
});

test("rejects missing goal and bad policy", () => {
  assert.throws(() => contextToCheckpoint({ files: [] }), /Missing goal/);
  assert.throws(() => contextToCheckpoint(PACKET, { thinking: "extreme" as never }), /Invalid thinking/);
  assert.throws(
    () => contextToCheckpoint(PACKET, { baseline: "x", baselineRecorded: { command: "x", content: "" } }),
    /not both/,
  );
  assert.throws(() => contextToCheckpoint(PACKET, { maxBaselineBytes: 64_001 }), /max baseline bytes/);
  assert.throws(() => contextToCheckpoint(PACKET, { baselineRecorded: { command: " " } as never }), /baseline recorded/);
});

test("CLI pipes stdin to stdout", () => {
  const p = spawnSync(process.execPath, [SCRIPT, "--thinking", "off", "--write-path", "src/a.ts"], {
    input: JSON.stringify(PACKET),
    encoding: "utf8",
  });
  assert.equal(p.status, 0, p.stderr);
  const cp = JSON.parse(p.stdout);
  assert.equal(cp.recommended_thinking, "off");
  assert.deepEqual(cp.task.write_paths, ["src/a.ts"]);
});

test("CLI exits 2 on error", () => {
  const p = spawnSync(process.execPath, [SCRIPT], { input: "{}", encoding: "utf8" });
  assert.equal(p.status, 2);
  assert.match(p.stderr, /Missing goal/);
});


test("recorded baseline wins over test_cmd and is tail-trimmed", () => {
  const content = `${"x".repeat(100)}\nFAIL é tail`;
  const cp = contextToCheckpoint(PACKET, {
    baselineRecorded: { command: "npm test -- a", content, exitCode: 1, isError: true },
    maxBaselineBytes: 60,
  }) as Record<string, any>;
  assert.equal("baseline_cmd" in cp, false);
  assert.equal(cp.baseline_recorded.command, "npm test -- a");
  assert.equal(cp.baseline_recorded.exitCode, 1);
  assert.ok(Buffer.byteLength(cp.baseline_recorded.content) <= 60);
  assert.match(cp.baseline_recorded.content, /earlier bytes omitted\][\s\S]*FAIL é tail$/);
  assert.match(cp.closing_anchor.say, /Baseline: `npm test -- a`/);
});

test("trimBaselineTail never splits a code point", () => {
  assert.equal(trimBaselineTail("short", 100), "short");
  const out = trimBaselineTail("é".repeat(50), 9);
  assert.ok(Buffer.byteLength(out) <= 9);
  assert.equal(out.includes("\uFFFD"), false);
});

test("packet invariants (human only) merge with policy invariants", () => {
  const cp = contextToCheckpoint(
    {
      ...PACKET,
      invariants: [
        { text: "Never edit generated/", authority: "human" },
        { text: "model guess", authority: "assistant" },
        "Keep API stable",
        { text: "Never edit generated/" },
      ],
    },
    { invariants: ["Keep API stable", "No new deps"] },
  ) as Record<string, any>;
  assert.deepEqual(cp.verified_invariants, ["Never edit generated/", "Keep API stable", "No new deps"]);
});

test("primer passes through", () => {
  const primer = { diagnosis: ["cache shared"], edit_plan: [{ path: "src/discounts.ts", change: "clone defaults" }] };
  const cp = contextToCheckpoint(PACKET, { primer }) as Record<string, any>;
  assert.deepEqual(cp.primer, primer);
});

test("toRetconContext emits retcon ContextPacket shape", () => {
  const rc = toRetconContext(
    { ...PACKET, invariants: [{ text: "Never mutate defaults", authority: "human" }] },
    { writePaths: ["src/discounts.ts"] },
  ) as Record<string, any>;
  assert.equal(rc.goal, "Fix promo cache mutation");
  assert.deepEqual(rc.targets, ["src/discounts.ts"]);
  assert.deepEqual(rc.write_paths, ["src/discounts.ts"]);
  assert.deepEqual(rc.files[1], { path: "src/pricing.ts", offset: 140, limit: 72, symbols: ["applyPromo"] });
  assert.deepEqual(rc.pitfalls, ["Promo cache mutates shared defaults"]);
  assert.deepEqual(rc.invariants, ["Never mutate defaults"]);
  assert.equal(rc.baseline_cmd, "npm test");
  assert.equal("schema_version" in rc || "closing_anchor" in rc || "query" in rc, false);
});

test("CLI --to-context, --baseline-recorded and --primer files", () => {
  const dir = mkdtempSync(join(tmpdir(), "r2r-"));
  const rec = join(dir, "rec.json");
  const primer = join(dir, "primer.json");
  writeFileSync(rec, JSON.stringify({ command: "npm test", content: "1 failing", exitCode: 1 }));
  writeFileSync(primer, JSON.stringify({ diagnosis: ["d"], edit_plan: [{ path: "a", change: "b" }] }));
  const cp = spawnSync(process.execPath, [SCRIPT, "--baseline-recorded", rec, "--primer", primer], {
    input: JSON.stringify(PACKET),
    encoding: "utf8",
  });
  assert.equal(cp.status, 0, cp.stderr);
  const out = JSON.parse(cp.stdout);
  assert.equal(out.baseline_recorded.content, "1 failing");
  assert.deepEqual(out.primer.diagnosis, ["d"]);
  const rc = spawnSync(process.execPath, [SCRIPT, "--to-context"], { input: JSON.stringify(PACKET), encoding: "utf8" });
  assert.equal(rc.status, 0, rc.stderr);
  assert.equal(JSON.parse(rc.stdout).goal, "Fix promo cache mutation");
  const both = spawnSync(process.execPath, [SCRIPT, "--baseline", "x", "--baseline-recorded", rec], {
    input: JSON.stringify(PACKET),
    encoding: "utf8",
  });
  assert.equal(both.status, 2);
  assert.match(both.stderr, /not both/);
});
