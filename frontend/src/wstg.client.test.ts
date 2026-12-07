import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { fileURLToPath } from "node:url";

const srcRoot = fileURLToPath(new URL(".", import.meta.url));

function readSources(dir = srcRoot): string {
  const chunks: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) {
      chunks.push(readSources(path));
      continue;
    }
    if (!/\.(ts|tsx)$/.test(entry.name)) continue;
    if (entry.name.endsWith(".test.ts") || entry.name.endsWith(".test.tsx")) continue;
    chunks.push(readFileSync(path, "utf8"));
  }
  return chunks.join("\n");
}

describe("WSTG CLNT client fixtures", () => {
  it("does not persist credentials in browser storage", () => {
    const source = readSources();
    expect(source).not.toMatch(/localStorage\.setItem\([^)]*password/i);
    expect(source).not.toMatch(/localStorage\.setItem\([^)]*token/i);
    expect(source).not.toMatch(/sessionStorage\.setItem\([^)]*password/i);
    expect(source).not.toMatch(/sessionStorage\.setItem\([^)]*token/i);
  });

  it("does not use Web Messaging or WebSockets in the UI bundle sources", () => {
    const source = readSources();
    expect(source).not.toMatch(/\bnew WebSocket\b/);
    expect(source).not.toMatch(/\.postMessage\(/);
  });

  it("avoids DOM XSS and HTML injection sinks", () => {
    const source = readSources();
    expect(source).not.toMatch(/dangerouslySetInnerHTML/);
    expect(source).not.toMatch(/\.innerHTML\s*=/);
    expect(source).not.toMatch(/\beval\s*\(/);
    expect(source).not.toMatch(/\bnew Function\s*\(/);
  });

  it("does not build dynamic stylesheet URLs from untrusted text", () => {
    const source = readSources();
    expect(source).not.toMatch(/url\s*\(\s*[`'"]?\s*javascript:/i);
  });
});
