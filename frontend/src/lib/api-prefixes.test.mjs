import assert from 'node:assert/strict';
import { readdir, readFile } from 'node:fs/promises';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const sourceRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const allowedPrefix = /^\/(?:api\/)?(?:auth|catalog|orders|club|payments|wallet)(?:\/|$)/;

async function sourceFiles(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const nested = await Promise.all(entries.map(async (entry) => {
    const absolute = path.join(directory, entry.name);
    if (entry.isDirectory()) return sourceFiles(absolute);
    return /\.(?:[cm]?[jt]sx?)$/.test(entry.name) ? [absolute] : [];
  }));
  return nested.flat();
}

function apiPathLiterals(source) {
  const paths = [];
  const call = /\b(?:api|authFetch)(?:\s*<[\s\S]{0,500}?>\s*)?\(\s*(['"`])([\s\S]*?)\1/g;
  for (const match of source.matchAll(call)) {
    const literal = match[2];
    const interpolation = literal.indexOf('${');
    paths.push(match[1] === '`' && interpolation >= 0 ? literal.slice(0, interpolation) : literal);
  }

  // A small number of components choose between literal endpoints before calling api(endpoint).
  for (const match of source.matchAll(/\b(?:const|let)\s+endpoint\s*=\s*([\s\S]*?);/g)) {
    for (const route of match[1].matchAll(/(['"`])([^'"`]+)\1/g)) {
      if (route[2].startsWith('/')) paths.push(route[2].split('${')[0]);
    }
  }
  return paths;
}

test('frontend API routes include a gateway service prefix', async () => {
  const files = await sourceFiles(sourceRoot);
  const violations = [];
  for (const file of files) {
    const source = await readFile(file, 'utf8');
    for (const route of apiPathLiterals(source)) {
      if (!allowedPrefix.test(route)) {
        violations.push(`${path.relative(sourceRoot, file)}: ${route}`);
      }
    }
  }
  assert.deepEqual(violations, [], `API routes missing a gateway service prefix:\n${violations.join('\n')}`);
});
