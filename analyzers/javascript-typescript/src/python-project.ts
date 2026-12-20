import { pythonReviewTarget } from "./python-subject.js";
import { Ajv2020 } from "ajv/dist/2020.js";
import { isDeepStrictEqual } from "node:util";
import type { SourceFacts } from "#source-facts/contract.mjs";
import type { Evidence } from "./evidence.js";

type Absent = { status: "single-file" | "unavailable" | "missing" };
export interface PythonProject {
  status: "complete"; version: 1 | 2 | 3 | 4; runId: string; auditId: string; selectionFingerprint: string;
  modules: {
    file: string; sha256: string; imports: string[];
    security: { api?: string; status?: string; reason?: string; kind: string; line: number; column: number }[];
    emptyHandlers: { id: string; classification: string; reasons: string[]; continuation: string }[];
    volumes: { id: string; tokens: number; unique: number }[];
  }[];
  tests: {
    file: string; sha256: string | null; status: "measured" | "generated" | "unavailable";
    cases: { member: string; line: number; status: "active" | "skipped" | "placeholder" | "conditional"; assertion: boolean;
      check?: "direct" | "delegated" | "none"; helper?: { file: string; member: string; line: number } | null }[];
  }[];
  documentation: Absent | {
    status: "measured"; file: string; sha256: string; substantive: boolean; usage: boolean; testing: boolean;
    signals?: Record<"usage" | "testing", { kind: "command" | "guide"; line: number } | null>;
  };
  dependencies: Absent | {
    status: "measured"; sha256: string; file?: string;
    requirements: { name: string; kind: string; scope?: string; group?: string; marker?: string | null;
      specifier?: string; match?: string; version?: string | null; pypi?: boolean; advisories?: string[] | null }[];
    lock?: { status: string; file?: string; reason?: string; records?: number; sha256?: string };
    includes?: { group: string; includes: string }[];
    snapshot?: { sha256: string; asOfUtc: string } | null;
  };
}

const object = (properties: Record<string, unknown>) => ({
  type: "object", required: Object.keys(properties), additionalProperties: false, properties
});
const array = (items: object) => ({ type: "array", items });
const text = { type: "string", minLength: 1 };
const flag = { type: "boolean" };
const count = { type: "integer", minimum: 0, maximum: Number.MAX_SAFE_INTEGER };
const line = { ...count, minimum: 1 };
const digest = { type: "string", pattern: "^[a-f0-9]{64}$" };
const measured = (fields: Record<string, unknown>) => ({ oneOf: [
  object({ status: { enum: ["single-file", "unavailable", "missing"] } }),
  object({ status: { const: "measured" }, sha256: digest, ...fields })
] });
const nullable = (schema: object) => ({ anyOf: [schema, { type: "null" }] });
const readmeSignal = nullable(object({ kind: { enum: ["command", "guide"] }, line }));
const securityFields = {
  api: text, status: { enum: ["assessed", "flagged", "unresolved"] }, reason: text
};
const dependencyFields = {
  scope: { enum: ["runtime", "extra", "build", "group"] }, group: { type: "string" },
  marker: nullable(text), specifier: { type: "string" }, version: nullable(text), pypi: flag,
  match: { enum: ["conditional", "direct-reference", "not-locked", "ambiguous", "unconstrained", "compatible", "incompatible"] },
  advisories: nullable({ ...array({ type: "string", pattern: "^[a-zA-Z0-9_.-]{1,128}$" }), uniqueItems: true })
};
const inventoryFields = (version: number) => ({
  file: { enum: ["pyproject.toml", "setup.cfg"] },
  includes: array(object({ group: text, includes: text })),
  snapshot: nullable(object({ sha256: digest, asOfUtc: { type: "string", pattern: "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$" } })),
  lock: version >= 4 ? { oneOf: [
    object({ status: { const: "missing" } }),
    object({ status: { const: "unavailable" }, reason: { enum: ["multiple-lockfiles", "unsupported-or-unreadable"] } }),
    object({ status: { const: "measured" }, file: { enum: ["uv.lock", "poetry.lock", "pylock.toml"] }, sha256: digest, records: count })
  ] } : { oneOf: [object({ status: { enum: ["missing", "unavailable"] } }),
    object({ status: { const: "measured" }, sha256: digest, records: count })] }
});
const validator = (version: number) => new Ajv2020().compile<PythonProject>(object({
  status: { const: "complete" }, version: { const: version }, runId: text, auditId: text, selectionFingerprint: digest,
  modules: array(object({
    file: text, sha256: digest, imports: { ...array(text), uniqueItems: true },
    security: array(object({ kind: { enum: ["dynamicShell", "disabledTlsVerification", "unsafeYamlLoader", ...(version >= 2 ? ["unverifiedContext"] : [])] }, line, column: count, ...(version >= 2 ? securityFields : {}) })),
    emptyHandlers: array(object({ id: digest, continuation: text, reasons: array(text),
      classification: { enum: ["unresolved", "unexplained-swallowing-candidate", "explicit-fallback", "propagation", "mixed-explicit-disposition"] } })),
    volumes: array(object({ id: digest, tokens: count, unique: count }))
  })),
  tests: array(object({
    file: text, sha256: { anyOf: [digest, { type: "null" }] }, status: { enum: ["measured", "generated", "unavailable"] },
    cases: array(object({ member: text, line, status: { enum: ["active", "skipped", "placeholder", ...(version >= 3 ? ["conditional"] : [])] },
      assertion: flag, ...(version >= 3 ? { check: { enum: ["direct", "delegated", "none"] },
        helper: nullable(object({ file: text, member: text, line })) } : {}) }))
  })),
  documentation: measured({ file: { type: "string", pattern: "^([Rr][Ee][Aa][Dd][Mm][Ee])([.](md|rst|txt))?$" },
    substantive: flag, usage: flag, testing: flag,
    ...(version >= 4 ? { signals: object({ usage: readmeSignal, testing: readmeSignal }) } : {}) }),
  dependencies: measured({ ...(version >= 2 ? inventoryFields(version) : {}), requirements: array(object({
    ...(version >= 2 ? dependencyFields : {}),
    name: { type: "string", pattern: "^[a-z0-9]+(-[a-z0-9]+)*$" },
    kind: { enum: ["unconstrained", "constrained", "insecure-url", "mutable-url", "immutable-url"] }
  })) })
}));

const validateLegacy = validator(1);
const validateHealth = validator(2);
const validateTesting = validator(3);
const validateCurrent = validator(4);

function checkHealth(project: PythonProject) {
  const report = project.dependencies;
  if (report.status === "measured") {
    for (const row of report.requirements) {
      const locked = ["compatible", "incompatible", "unconstrained"].includes(row.match!);
      if (locked !== Boolean(row.version) || (locked && report.lock?.status !== "measured") ||
          Boolean(row.marker) !== (row.match === "conditional") ||
          (!row.marker && row.kind.endsWith("-url") !== (row.match === "direct-reference")) ||
          (row.pypi && !locked) || (row.advisories && (!report.snapshot || !row.pypi)) ||
          (row.kind === "constrained") !== Boolean(row.specifier) ||
          (row.match === "unconstrained" && row.kind !== "unconstrained") ||
          (["compatible", "incompatible"].includes(row.match!) && row.kind !== "constrained"))
        throw new Error("Inconsistent Python dependency observation.");
    }
  }
  const flagged = new Map([["nonliteral-command", "dynamicShell"], ["verify-false", "disabledTlsVerification"],
    ["unverified-context", "unverifiedContext"], ["unsafe-loader", "unsafeYamlLoader"]]);
  const unresolved = ["ambiguous-binding", "unknown-loader", "dynamic-option", "positional-option", "unknown-command"];
  const assessed = ["safe-loader", "literal-command", "shell-disabled-or-default", "verify-enabled-or-default", "default-context"];
  for (const file of project.modules) for (const site of file.security) {
    const valid = site.status === "flagged" ? flagged.get(site.reason!) === site.kind :
      (site.status === "assessed" ? assessed : unresolved).includes(site.reason!);
    if (!valid) throw new Error("Inconsistent Python security observation.");
  }
}

/** Replay uses retained source identities and measurements, never the current worktree. */
export function validateProject(value: unknown, facts: SourceFacts, subject: Evidence["subject"],
  ids: { runId: string; auditId: string }, version: 1 | 2 | 3 | 4): asserts value is PythonProject {
  const validate = version === 1 ? validateLegacy : version === 2 ? validateHealth : version === 3 ? validateTesting : validateCurrent;
  if (!validate(value)) throw new Error("Invalid Python project measurements: " + JSON.stringify(validate.errors));
  if (version >= 2) checkHealth(value);
  const doc = value.documentation;
  if (version >= 4 && doc.status === "measured" &&
    (doc.usage !== Boolean(doc.signals?.usage) || doc.testing !== Boolean(doc.signals?.testing)))
    throw new Error("Inconsistent Python documentation evidence.");
  if (version >= 3) {
    const files = new Set(value.tests.filter(f => f.status === "measured").map(f => f.file));
    for (const file of value.tests) for (const row of file.cases) {
      if ((row.check !== "none") !== row.assertion || (row.status !== "active" && row.assertion) ||
          Boolean(row.helper) !== (row.check === "delegated") || (row.helper && !files.has(row.helper.file)))
        throw new Error("Inconsistent Python testing evidence.");
    }
  }
  const selection = facts.selection!;
  if (value.runId !== ids.runId || value.auditId !== ids.auditId || value.selectionFingerprint !== selection.configurationFingerprint)
    throw new Error("Python project invocation or selection mismatch.");
  const single = pythonReviewTarget(subject) !== subject.root;
  if ([value.documentation, value.dependencies].some(report => (report.status === "single-file") !== single))
    throw new Error("Python project scope mismatch.");
  const sources = selection.files.filter(f => f.category === "production" && f.disposition === "analyzed");
  const expected = new Map(facts.functions.filter(f => f.population === "production").map(f => [f.id, f.file]));
  if (!isDeepStrictEqual(sources.map(f => [f.file, f.contentSha256]), value.modules.map(f => [f.file, f.sha256])))
    throw new Error("Python project module provenance mismatch.");
  for (const file of value.modules) {
    for (const row of file.volumes) {
      if (expected.get(row.id) !== file.file || row.unique > row.tokens || (!row.unique && row.tokens))
        throw new Error("Invalid Python function volume or ownership.");
      expected.delete(row.id);
    }
    if (new Set(file.security.map(s => [s.line, s.column].join("/"))).size !== file.security.length)
      throw new Error("Duplicate Python security site.");
  }
  if (expected.size) throw new Error("Missing Python production function volumes.");
  const tests = selection.files.filter(f => f.category === "test" && ["test-path-convention", "explicit-test-path"].includes(f.reason));
  if (tests.length !== value.tests.length || value.tests.some((file, index) => {
    const source = tests[index];
    return file.file !== source.file || (source.contentSha256 !== null && file.sha256 !== source.contentSha256) ||
      (file.sha256 === null) !== (file.status === "unavailable") || (file.status !== "measured" && file.cases.length > 0) ||
      new Set(file.cases.map(t => t.line)).size !== file.cases.length;
  })) throw new Error("Invalid Python test inventory.");
}
