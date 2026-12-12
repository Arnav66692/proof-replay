// Independent Optdigits reader. Only features cross stdin, never labels.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const stackId = hashes => sha(JSON.stringify(hashes));
const isObject = x => x !== null && typeof x === 'object' && !Array.isArray(x);
const isHash = x => typeof x === 'string' && /^[0-9a-f]{64}$/.test(x);
const utf8 = new TextDecoder('utf-8', { fatal: true });
const parse = bytes => JSON.parse(utf8.decode(bytes));

function check(test, reason) {
  if (!test) throw new Error(reason);
}

function fields(obj, names) {
  check(isObject(obj) && Object.keys(obj).length === names.length &&
    names.every(name => Object.hasOwn(obj, name)), 'invalid release schema');
}

function decode(value) {
  check(typeof value === 'string', 'expected encoded component');
  const data = Buffer.from(value, 'base64');
  check(data.toString('base64') === value, 'invalid base64');
  return data;
}

function bundle(dir) {
  const head = readFileSync(join(dir, 'HEAD'), 'utf8');
  check(/^[0-9a-f]{64}\n$/.test(head), 'invalid HEAD');
  const id = head.slice(0, -1);
  const bytes = readFileSync(join(dir, 'releases', id));
  check(sha(bytes) === id, 'release digest mismatch');
  const release = parse(bytes);
  fields(release, ['version', 'base', 'patches', 'evaluation', 'previous']);
  const { version, base, patches, evaluation, previous } = release;
  check(version === 1 && Array.isArray(patches) &&
    (previous === null || isHash(previous)), 'invalid release');
  const parts = [decode(base)];
  const hashes = [sha(parts[0])];
  for (const patch of patches) {
    fields(patch, ['parent', 'data']);
    check(patch.parent === stackId(hashes), 'patch dependency mismatch');
    const data = decode(patch.data);
    hashes.push(sha(data));
    parts.push(data);
  }
  fields(evaluation, ['id', 'approved', 'stack', 'metrics']);
  check(typeof evaluation.id === 'string' && evaluation.id.trim() &&
    isObject(evaluation.metrics) && evaluation.approved === true &&
    evaluation.stack === stackId(hashes), 'missing or mismatched approval');
  return parts;
}

function loose(dir) {
  const parts = [readFileSync(join(dir, 'base'))];
  for (const name of ['A', 'B']) {
    try {
      parts.push(readFileSync(join(dir, name)));
    } catch (error) {
      if (error.code !== 'ENOENT') throw error;
    }
  }
  return parts;
}

function predict(parts, rows) {
  const weights = Array.from({ length: 10 }, () => Array(65).fill(0n));
  for (const part of parts) {
    const matrix = parse(part);
    check(Array.isArray(matrix) && matrix.length === 10, 'expected 10 classes');
    matrix.forEach((row, digit) => {
      check(Array.isArray(row) && row.length === 65 && row.every(Number.isSafeInteger),
        'expected 64 integer weights and a bias');
      row.forEach((value, i) => { weights[digit][i] += BigInt(value); });
    });
  }
  check(Array.isArray(rows), 'expected feature rows');
  return rows.map(row => {
    check(Array.isArray(row) && row.length === 64 && row.every(Number.isSafeInteger),
      'expected 64 integer features');
    const x = [...row.map(BigInt), 1n];
    const scores = weights.map(w => w.reduce((sum, a, i) => sum + a * x[i], 0n));
    return scores.reduce((best, s, i) => s > scores[best] ? i : best, 0);
  });
}

try {
  const [mode, dir] = process.argv.slice(2);
  check(process.argv.length === 4 && ['bundle', 'loose'].includes(mode),
    'usage: node reader.mjs bundle|loose DIRECTORY < features.json');
  const parts = mode === 'bundle' ? bundle(dir) : loose(dir);
  const predictions = predict(parts, parse(readFileSync(0)));
  console.log(JSON.stringify({ stack: stackId(parts.map(sha)), predictions }));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
