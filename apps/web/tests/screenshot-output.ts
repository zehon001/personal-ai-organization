import { resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

export function screenshotDirectory(suite: string) {
  const custom = process.env.PAO_E2E_SCREENSHOTS_DIR;
  return custom
    ? resolve(custom) + sep
    : fileURLToPath(new URL(`../../../test-results/screenshots/${suite}/`, import.meta.url));
}
