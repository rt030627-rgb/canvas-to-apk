import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';

const packageRoot = process.argv[2];
if (!packageRoot) {
  throw new Error('usage: node react_identity_probe.mjs <node_modules-root-with-react-copy>');
}
const require = createRequire(import.meta.url);
const root = resolve(packageRoot);
const ReactA = require(resolve(root, 'react'));
const ReactB = require(resolve(root, 'react-copy'));
const ReactDOMServer = require(resolve(root, 'react-dom/server'));

function SharedHook() {
  const [value] = ReactA.useState('same-instance');
  return ReactA.createElement('span', null, value);
}

function DuplicateHook() {
  const [value] = ReactB.useState('duplicate-instance');
  return ReactA.createElement('span', null, value);
}

const warnings = [];
const originalConsoleError = console.error;
let sameSingletonMarkup;
let duplicateCopyError = null;
try {
  console.error = (...parts) => warnings.push(parts.map(String).join(' '));
  sameSingletonMarkup = ReactDOMServer.renderToString(ReactA.createElement(SharedHook));
  try {
    ReactDOMServer.renderToString(ReactA.createElement(DuplicateHook));
  } catch (error) {
    duplicateCopyError = String(error.message).split('\n')[0];
  }
} finally {
  console.error = originalConsoleError;
}

const invalidHookWarning = warnings.some((warning) => warning.includes('Invalid hook call'));
assert.equal(ReactA.version, '18.2.0');
assert.notEqual(ReactA, ReactB);
assert.equal(sameSingletonMarkup, '<span>same-instance</span>');
assert.ok(duplicateCopyError);
assert.ok(invalidHookWarning);

console.log(
  JSON.stringify(
    {
      react_version: ReactA.version,
      renderer_uses_react_a: true,
      duplicate_react_exports_are_same_object: ReactA === ReactB,
      same_singleton_hook_render: sameSingletonMarkup,
      duplicate_copy_hook_error: duplicateCopyError,
      invalid_hook_call_warning_observed: invalidHookWarning,
    },
    null,
    2,
  ),
);
