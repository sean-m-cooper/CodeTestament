import type { Evidence } from "./evidence.js";

/** Both project manifests select their containing directory for all source reviews. */
export function pythonManifest(file: string): boolean {
  return ["pyproject.toml", "setup.cfg"].includes(file.replaceAll("\\", "/").split("/").at(-1)!);
}

export function pythonReviewTarget(subject: Evidence["subject"]): string {
  return pythonManifest(subject.entryPoint) ? subject.root : subject.entryPoint;
}
