import { Ajv2020 } from "ajv/dist/2020.js";
import { isDeepStrictEqual } from "node:util";
import type { SourceFacts } from "#source-facts/contract.mjs";
import type { Evidence } from "./evidence.js";

type Absent = { status: "single-file" | "unavailable" | "missing" };
export interface PythonProject {
  status: "complete"; version: 1; runId: string; auditId: string; selectionFingerprint: string;
  modules: {
    file: string; sha256: string; imports: string[];
    security: { kind: string; line: number; column: number }[];
    emptyHandlers: { id: string; classification: string; reasons: string[]; continuation: string }[];
    volumes: { id: string; tokens: number; unique: number }[];
  }[];
  tests: {
    file: string; sha256: string | null; status: "measured" | "generated" | "unavailable";
    cases: { member: string; line: number; status: "active" | "skipped" | "placeholder"; assertion: boolean }[];
  }[];
  documentation: Absent | {
    status: "measured"; file: string; sha256: string; substantive: boolean; usage: boolean; testing: boolean;
  };
  dependencies: Absent | {
    status: "measured"; sha256: string; requirements: { name: string; kind: string }[];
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
const validate = new Ajv2020().compile<PythonProject>(object({
  status: { const: "complete" }, version: { const: 1 }, runId: text, auditId: text, selectionFingerprint: digest,
  modules: array(object({
    file: text, sha256: digest, imports: { ...array(text), uniqueItems: true },
    security: array(object({ kind: { enum: ["dynamicShell", "disabledTlsVerification", "unsafeYamlLoader"] }, line, column: count })),
    emptyHandlers: array(object({ id: digest, continuation: text, reasons: array(text),
      classification: { enum: ["unresolved", "unexplained-swallowing-candidate", "explicit-fallback", "propagation", "mixed-explicit-disposition"] } })),
    volumes: array(object({ id: digest, tokens: count, unique: count }))
  })),
  tests: array(object({
    file: text, sha256: { anyOf: [digest, { type: "null" }] }, status: { enum: ["measured", "generated", "unavailable"] },
    cases: array(object({ member: text, line, status: { enum: ["active", "skipped", "placeholder"] }, assertion: flag }))
  })),
  documentation: measured({ file: { type: "string", pattern: "^([Rr][Ee][Aa][Dd][Mm][Ee])([.](md|rst|txt))?$" },
    substantive: flag, usage: flag, testing: flag }),
  dependencies: measured({ requirements: array(object({
    name: { type: "string", pattern: "^[a-z0-9]+(-[a-z0-9]+)*$" },
    kind: { enum: ["unconstrained", "constrained", "insecure-url", "mutable-url", "immutable-url"] }
  })) })
}));

/** Replay uses retained source identities and measurements, never the current worktree. */
export function validateProject(value: unknown, facts: SourceFacts, subject: Evidence["subject"],
  ids: { runId: string; auditId: string }): asserts value is PythonProject {
  if (!validate(value)) throw new Error("Invalid Python project measurements: " + JSON.stringify(validate.errors));
  const selection = facts.selection!;
  if (value.runId !== ids.runId || value.auditId !== ids.auditId || value.selectionFingerprint !== selection.configurationFingerprint)
    throw new Error("Python project invocation or selection mismatch.");
  const single = subject.entryPoint !== subject.root && !subject.entryPoint.replaceAll("\\", "/").endsWith("/pyproject.toml");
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
