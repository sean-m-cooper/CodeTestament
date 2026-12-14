#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { parseArgs } from 'node:util';
import { analyzeRust } from './rust-analyzer.js';
import { rustVersion } from './rust-scoring.js';
import { validateEvidence } from './evidence-tools.js';

try {
  const { values } = parseArgs({ options: { project: { type: 'string' }, 'scorecard-output': { type: 'string' },
    'run-id': { type: 'string' }, 'audit-id': { type: 'string' }, 'dependency-metadata': { type: 'boolean' }, help: { type: 'boolean', short: 'h' }, version: { type: 'boolean' } } });
  if (values.help) console.log('codetestament-rust: Rust crate/workspace source scorecards\n--project <Cargo.toml|directory> --scorecard-output <new.json> [--dependency-metadata]\nRequires Cargo for offline workspace discovery. Packaged syn/WASM parser never builds or runs target code.\nAll nine dimensions have scoped policies; missing populations or dependency evidence stay unavailable.\n--dependency-metadata invokes separately installed cargo-audit against Cargo.lock and may fetch RustSec data.\n--run-id <uuid> --audit-id <uuid>. Exit 0 complete, 2 invalid/incomplete. No CSV.');
  else if (values.version) console.log(rustVersion);
  else {
    if (!values.project || !values['scorecard-output']) throw new Error('--project and --scorecard-output are required.');
    const output = path.resolve(values['scorecard-output']);
    if (path.extname(output) !== '.json' || fs.existsSync(output)) throw new Error('Evidence output must be a new .json file.');
    const evidence = await analyzeRust({ project: values.project, runId: values['run-id'], auditId: values['audit-id'], dependencyMetadata: values['dependency-metadata'] });
    validateEvidence(evidence); fs.mkdirSync(path.dirname(output), { recursive: true });
    fs.writeFileSync(output, JSON.stringify(evidence, null, 2) + '\n', { flag: 'wx' });
    console.log(`Rust ${evidence.analysis.status}; ${evidence.population.members} production bodies. Evidence: ${output}`);
    process.exitCode = evidence.analysis.status === 'complete' ? 0 : 2;
  }
} catch (error) { console.error(error instanceof Error ? error.message : error); process.exitCode = 2; }
