#!/usr/bin/env node
// Zero-dependency Day-1 budget & repo.map/1 generator (Node 20+).
// Reads thresholds from .agents/foundation.json, validates .agents/waivers.json,
// checks branching factor and external env/host closure, and emits .agents/maps/root.map.json
// plus src/features/<name>/cell.map.json.
import fs from "node:fs";
import path from "node:path";
import process from "node:process";

const ROOT = process.cwd();
const SRC_DIR = path.join(ROOT, "src");
const FOUNDATION_PATH = path.join(ROOT, ".agents/foundation.json");
const ROOT_MAP_PATH = path.join(ROOT, ".agents/maps/root.map.json");
const WAIVERS_PATH = path.join(ROOT, ".agents/waivers.json");
const CREDS_PATH = path.join(ROOT, ".agents/credentials.yaml");
const SYS_CONTEXT_PATH = path.join(ROOT, ".agents/system-context.yaml");
const WRITE_MAP = process.argv.includes("--write");
const TODAY = new Date().toISOString().slice(0, 10);

const DEFAULT_BUDGETS = {
  enforce_cell_budgets: false,
  max_file_loc: 400,
  warn_children: 12,
  max_children: 15,
  warn_cell_loc: 5000,
  max_cell_loc: 10000,
  warn_cell_tokens: 35000,
  max_cell_tokens: 65000,
  warn_app_loc: 30000,
};

const SOURCE_EXTS = new Set([".ts", ".tsx", ".js", ".jsx", ".css"]);
const IGNORED_DIRS = new Set(["node_modules", "dist", "build", ".git", "coverage"]);
const TEST_RE = /(\.(test|spec|fixture)\.[jt]sx?$)|(^|\/)__tests__\//;
const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const ENV_RE = /\b(?:process\.env|import\.meta\.env)\.([A-Z][A-Z0-9_]{2,})\b/g;
const URL_HOST_RE = /https?:\/\/([A-Za-z0-9.-]+\.[A-Za-z]{2,})/g;
const INV_RE = /@inv\s+(INV-[A-Z0-9-]+)/g;
const BUILTIN_ENVS = new Set(["NODE_ENV", "MODE", "DEV", "PROD", "BASE_URL", "SSR"]);
const SAFE_HOSTS = new Set(["localhost", "127.0.0.1", "0.0.0.0", "example.com", "www.w3.org"]);

const toPosix = (filePath) => filePath.split(path.sep).join("/");

function readJson(filePath, errors) {
  if (!fs.existsSync(filePath)) return null;
  try {
    return JSON.parse(fs.readFileSync(filePath, "utf8"));
  } catch (err) {
    errors.push(`Invalid JSON in ${toPosix(path.relative(ROOT, filePath))}: ${err.message}`);
    return null;
  }
}

function parseFlatYaml(filePath) {
  if (!fs.existsSync(filePath)) return null;
  const entries = {};
  let current = null;
  for (const raw of fs.readFileSync(filePath, "utf8").split(/\r?\n/)) {
    const line = raw.split(" #", 1)[0].trimEnd();
    if (!line.trim() || line.trimStart().startsWith("#")) continue;
    if (!/^\s/.test(line)) {
      current = line.replace(/:$/, "").trim();
      entries[current] ||= {};
      continue;
    }
    const idx = line.indexOf(":");
    if (idx === -1 || !current) continue;
    entries[current][line.slice(0, idx).trim()] = line.slice(idx + 1).trim();
  }
  return entries;
}

function parseYamlList(raw) {
  if (!raw) return [];
  const inner = raw.trim().replace(/^\[/, "").replace(/\]$/, "");
  return inner.split(",").map((s) => s.trim().replace(/^["']|["']$/g, "")).filter(Boolean);
}

function loadBudgets(errors) {
  const record = readJson(FOUNDATION_PATH, errors);
  const overrides = record && typeof record.budgets === "object" ? record.budgets : {};
  return { ...DEFAULT_BUDGETS, ...overrides };
}

function loadWaivers(errors) {
  const active = new Set();
  if (!fs.existsSync(WAIVERS_PATH)) return active;
  const data = readJson(WAIVERS_PATH, errors);
  if (!data) return active;
  if (data.schema !== "repo.waivers/1" || !Array.isArray(data.waivers)) {
    errors.push(".agents/waivers.json must use schema 'repo.waivers/1' with a 'waivers' array.");
    return active;
  }
  for (const waiver of data.waivers) {
    const id = waiver?.id || "<unnamed>";
    for (const req of ["id", "kind", "target", "owner", "expires_at", "reason"]) {
      if (!waiver?.[req] || typeof waiver[req] !== "string" || !waiver[req].trim()) {
        errors.push(`Waiver ${id} is missing required field '${req}'.`);
      }
    }
    if (typeof waiver?.expires_at === "string") {
      if (!ISO_DATE_RE.test(waiver.expires_at)) {
        errors.push(`Waiver ${id} expires_at '${waiver.expires_at}' must be YYYY-MM-DD.`);
      } else if (waiver.expires_at < TODAY) {
        errors.push(`Waiver ${id} (${waiver.kind}:${waiver.target}) expired on ${waiver.expires_at}. Prune or migrate.`);
      } else {
        active.add(`${waiver.kind}:${waiver.target}`);
      }
    }
  }
  return active;
}

function loadExternalDeclarations() {
  const envs = new Set(BUILTIN_ENVS);
  const hosts = new Set(SAFE_HOSTS);
  for (const name of [".env.example", ".env.sample"]) {
    const candidate = path.join(ROOT, name);
    if (!fs.existsSync(candidate)) continue;
    for (const line of fs.readFileSync(candidate, "utf8").split(/\r?\n/)) {
      if (!line.trim() || line.trimStart().startsWith("#") || !line.includes("=")) continue;
      envs.add(line.split("=", 1)[0].trim());
    }
  }
  const creds = parseFlatYaml(CREDS_PATH);
  if (creds) Object.keys(creds).forEach((k) => envs.add(k));
  const sys = parseFlatYaml(SYS_CONTEXT_PATH);
  if (sys) {
    for (const fields of Object.values(sys)) {
      parseYamlList(fields.env_vars).forEach((v) => envs.add(v));
      parseYamlList(fields.credentials).forEach((v) => envs.add(v));
      parseYamlList(fields.hosts).forEach((h) => hosts.add(h.toLowerCase()));
    }
  }
  return { envs, hosts, hasSystemContext: sys !== null };
}

function walkFiles(dir, out = []) {
  if (!fs.existsSync(dir)) return out;
  const entries = fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name));
  for (const entry of entries) {
    if (IGNORED_DIRS.has(entry.name)) continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walkFiles(full, out);
    else if (SOURCE_EXTS.has(path.extname(entry.name))) out.push(full);
  }
  return out;
}

function measureFile(filePath) {
  const raw = fs.readFileSync(filePath, "utf8");
  let loc = 0;
  for (const line of raw.split(/\r?\n/)) {
    const t = line.trim();
    if (t.length > 0 && !t.startsWith("//")) loc += 1;
  }
  return { loc, tokens: Math.ceil(raw.length / 4), raw };
}

function parseBarrel(featureDir) {
  const barrel = ["index.ts", "index.tsx"].map((f) => path.join(featureDir, f)).find((candidate) => fs.existsSync(candidate));
  if (!barrel) return { entry: null, exports: [] };
  const raw = fs.readFileSync(barrel, "utf8");
  const symbols = new Set();
  const declarationRe = /^\s*export\s+(?:declare\s+)?(?:async\s+)?(?:const|let|function|class|type|interface|enum)\s+([A-Za-z0-9_$]+)/gm;
  for (const match of raw.matchAll(declarationRe)) symbols.add(match[1]);
  for (const match of raw.matchAll(/export\s+(?:type\s+)?\{([^}]+)\}/g)) {
    for (const part of match[1].split(",")) {
      const cleaned = part.replace(/^\s*type\s+/, "").trim();
      const alias = cleaned.split(/\s+as\s+/i).pop()?.trim();
      if (alias) symbols.add(alias);
    }
  }
  for (const match of raw.matchAll(/export\s+\*\s+from\s+["']([^"']+)["']/g)) symbols.add(`* from ${match[1]}`);
  return { entry: toPosix(path.relative(ROOT, barrel)), exports: [...symbols].sort() };
}

function measureUnit(name, dirPath, maxFileLoc) {
  const files = walkFiles(dirPath);
  let loc = 0, testLoc = 0, tokens = 0;
  const contractRefs = new Set(), invariants = new Set(), envRefs = new Set(), hostRefs = new Set();
  const oversizedFiles = [];
  for (const file of files) {
    const rel = toPosix(path.relative(ROOT, file));
    const isTest = TEST_RE.test(rel);
    const stats = measureFile(file);
    tokens += stats.tokens;
    for (const match of stats.raw.matchAll(INV_RE)) invariants.add(match[1]);
    if (isTest) {
      testLoc += stats.loc;
      continue;
    }
    loc += stats.loc;
    if (stats.loc > maxFileLoc) oversizedFiles.push({ file: rel, loc: stats.loc });
    for (const match of stats.raw.matchAll(/from\s+["']([^"']*contracts[^"']*)["']/g)) contractRefs.add(match[1]);
    for (const match of stats.raw.matchAll(ENV_RE)) envRefs.add(match[1]);
    for (const match of stats.raw.matchAll(URL_HOST_RE)) hostRefs.add(match[1].toLowerCase());
  }
  return {
    name, path: toPosix(path.relative(ROOT, dirPath)), files: files.length,
    loc, testLoc, tokens,
    contractRefs: [...contractRefs].sort(), invariants: [...invariants].sort(),
    envRefs: [...envRefs].sort(), hostRefs: [...hostRefs].sort(), oversizedFiles,
  };
}

function syncJsonFile(targetPath, obj, errors) {
  const rel = toPosix(path.relative(ROOT, targetPath));
  const serialized = `${JSON.stringify(obj, null, 2)}\n`;
  if (WRITE_MAP) {
    fs.mkdirSync(path.dirname(targetPath), { recursive: true });
    const tmp = `${targetPath}.tmp`;
    fs.writeFileSync(tmp, serialized, "utf8");
    fs.renameSync(tmp, targetPath);
    console.log(`Updated ${rel}`);
    return;
  }
  const existing = fs.existsSync(targetPath) ? fs.readFileSync(targetPath, "utf8") : "";
  if (existing !== serialized) errors.push(`${rel} is stale. Run \`mise run maps:write\` and commit.`);
}

function main() {
  const errors = [], warnings = [];
  const budgets = loadBudgets(errors);
  const waivers = loadWaivers(errors);
  const externals = loadExternalDeclarations();

  const layers = ["shell", "kernel", "contracts", "flows"].map((layer) =>
    measureUnit(layer, path.join(SRC_DIR, layer), budgets.max_file_loc)
  );
  const featuresDir = path.join(SRC_DIR, "features");
  const featureNames = fs.existsSync(featuresDir)
    ? fs.readdirSync(featuresDir, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name).sort()
    : [];

  const features = featureNames.map((name) => {
    const dirPath = path.join(featuresDir, name);
    const metrics = measureUnit(name, dirPath, budgets.max_file_loc);
    const barrel = parseBarrel(dirPath);
    if (!barrel.entry) errors.push(`Feature '${name}' is missing a public barrel (index.ts or index.tsx).`);
    return { ...metrics, entry: barrel.entry, exports: barrel.exports };
  });

  for (const unit of [...layers, ...features]) {
    for (const item of unit.oversizedFiles) {
      if (!waivers.has(`file-loc:${item.file}`)) {
        errors.push(`File ceiling exceeded: ${item.file} has ${item.loc} LoC (max ${budgets.max_file_loc}).`);
      }
    }
    for (const envVar of unit.envRefs) {
      if (!externals.envs.has(envVar) && !waivers.has(`env-closure:${envVar}`)) {
        errors.push(`Undeclared env var '${envVar}' in ${unit.path}. Declare in .env.example and .agents/credentials.yaml.`);
      }
    }
    for (const host of unit.hostRefs) {
      if (!externals.hosts.has(host) && !waivers.has(`host-closure:${host}`)) {
        const msg = `Undeclared external host '${host}' in ${unit.path}. Declare in .agents/system-context.yaml.`;
        if (externals.hasSystemContext) errors.push(msg);
        else warnings.push(msg);
      }
    }
  }

  if (features.length > budgets.max_children) {
    const msg = `Root has ${features.length} features (max_children ${budgets.max_children}). Group into domains/.`;
    if (budgets.enforce_cell_budgets && !waivers.has("branch-factor:app-root")) errors.push(msg);
    else warnings.push(msg);
  } else if (features.length >= budgets.warn_children) {
    warnings.push(`Root has ${features.length} features (warn_children ${budgets.warn_children}). Plan domain grouping.`);
  }

  for (const feature of features) {
    const cellMapPath = path.join(ROOT, feature.path, "cell.map.json");
    syncJsonFile(cellMapPath, {
      schema: "repo.map/1",
      kind: "cell",
      id: feature.name,
      path: feature.path,
      budgets: { max_children: 0, max_loc: budgets.max_cell_loc, max_tokens: budgets.max_cell_tokens },
      metrics: { files: feature.files, loc: feature.loc, test_loc: feature.testLoc, tokens: feature.tokens, child_count: 0 },
      surface: { entry: feature.entry, exports: feature.exports, contract_refs: feature.contractRefs, invariants: feature.invariants, env_refs: feature.envRefs },
    }, errors);

    if (feature.loc > budgets.max_cell_loc || feature.tokens > budgets.max_cell_tokens) {
      const msg = `Cell '${feature.name}' exceeds cap (${feature.loc} LoC / ${feature.tokens} tokens). Split into domains/<name>/cells/*.`;
      if (budgets.enforce_cell_budgets && !waivers.has(`cell-budget:${feature.name}`)) errors.push(msg);
      else warnings.push(msg);
    } else if (feature.loc > budgets.warn_cell_loc || feature.tokens > budgets.warn_cell_tokens) {
      warnings.push(`Cell '${feature.name}' crossed Stage-1 tripwire (${feature.loc} LoC / ${feature.tokens} tokens). Plan workspace extraction.`);
    }
  }

  const allUnits = [...layers, ...features];
  const totalFiles = allUnits.reduce((total, unit) => total + unit.files, 0);
  const totalLoc = allUnits.reduce((total, unit) => total + unit.loc, 0);
  const totalTokens = allUnits.reduce((total, unit) => total + unit.tokens, 0);

  if (totalLoc > budgets.warn_app_loc) {
    warnings.push(`App reached ${totalLoc} LoC (tripwire ${budgets.warn_app_loc}). Consider workspace cells and repo-topo.`);
  }

  syncJsonFile(ROOT_MAP_PATH, {
    schema: "repo.map/1",
    kind: "root",
    id: "app-root",
    path: ".",
    budgets: { max_children: budgets.max_children, max_loc: budgets.max_cell_loc, max_tokens: budgets.max_cell_tokens },
    metrics: { files: totalFiles, loc: totalLoc, tokens: totalTokens, child_count: features.length },
    layers: Object.fromEntries(layers.map((layer) => [layer.name, { path: layer.path, files: layer.files, loc: layer.loc, test_loc: layer.testLoc, tokens: layer.tokens }])),
    children: features.map((feature) => ({
      id: feature.name, kind: "cell", path: feature.path, map_path: `${feature.path}/cell.map.json`,
      loc: feature.loc, tokens: feature.tokens, exports_count: feature.exports.length,
    })),
  }, errors);

  for (const warning of warnings) console.warn(`WARN: ${warning}`);
  for (const e of errors) console.error(`FAIL: ${e}`);
  if (errors.length > 0) process.exitCode = 1;
}

main();
