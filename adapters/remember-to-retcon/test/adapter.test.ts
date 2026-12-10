import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { contextToCheckpoint } from "../remember-to-retcon.ts";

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
  assert.match(cp.closing_anchor.say, /Files read: src\/discounts\.ts, src\/pricing\.ts/);
  assert.equal("future_field" in cp, false);
});

test("policy overrides packet defaults", () => {
  const cp = contextToCheckpoint(PACKET, {
    goal: "Other goal",
    thinking: "high",
    promptStyle: "contract",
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
  assert.deepEqual(cp.options, { maxReadBytes: 32000, maxSingleFileBytes: 14000, prompt_style: "contract" });
});

test("minimal packet omits optional blocks", () => {
  const cp = contextToCheckpoint({ query: { goal: "g" }, files: [] }) as Record<string, any>;
  assert.deepEqual(Object.keys(cp).sort(), ["closing_anchor", "files", "recommended_thinking", "schema_version", "task"]);
});

test("rejects missing goal and bad policy", () => {
  assert.throws(() => contextToCheckpoint({ files: [] }), /Missing goal/);
  assert.throws(() => contextToCheckpoint(PACKET, { thinking: "extreme" as never }), /Invalid thinking/);
  assert.throws(() => contextToCheckpoint(PACKET, { promptStyle: "loud" as never }), /Invalid prompt style/);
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
