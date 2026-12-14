import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

/** Packaged syn parser: no filesystem preopens, environment, target imports or macro execution. */
export async function rustParse(request: unknown): Promise<any> {
  const { WASI } = await import('node:wasi');
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'codetestament-rust-'));
  const input = path.join(directory, 'input'), output = path.join(directory, 'output'), errors = path.join(directory, 'errors');
  fs.writeFileSync(input, JSON.stringify(request));
  const handles = [fs.openSync(input, 'r'), fs.openSync(output, 'w'), fs.openSync(errors, 'w')];
  try {
    const wasi = new WASI({ version: 'preview1', args: ['codetestament-rust-facts'], env: {}, preopens: {},
      stdin: handles[0], stdout: handles[1], stderr: handles[2], returnOnExit: true });
    const module = await WebAssembly.compile(fs.readFileSync(new URL('../dist/rust/codetestament-rust-facts.wasm', import.meta.url)));
    const instance = await WebAssembly.instantiate(module, { wasi_snapshot_preview1: wasi.wasiImport });
    const code = wasi.start(instance);
    if (code !== 0) throw new Error(`Rust parser failed (${code}): ${fs.readFileSync(errors, 'utf8').slice(0, 2000)}`);
    return JSON.parse(fs.readFileSync(output, 'utf8'));
  } finally {
    for (const handle of handles) fs.closeSync(handle);
    for (const file of [input, output, errors]) fs.unlinkSync(file);
    fs.rmdirSync(directory);
  }
}
