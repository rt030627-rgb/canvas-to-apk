import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createServer } from 'node:http';

const temp = await mkdtemp(join(tmpdir(), 'c2a-esm-graph-'));
let server;

try {
  await writeFile(join(temp, 'identity.mjs'), 'export const identity = {};\n');
  await writeFile(
    join(temp, 'same-a.mjs'),
    "import { identity } from './identity.mjs'; export { identity };\n",
  );
  await writeFile(
    join(temp, 'same-b.mjs'),
    "import { identity } from './identity.mjs'; export { identity };\n",
  );
  await writeFile(
    join(temp, 'cycle-a.mjs'),
    "import { valueB } from './cycle-b.mjs'; export const valueA = 'A'; export const viaB = () => valueB;\n",
  );
  await writeFile(
    join(temp, 'cycle-b.mjs'),
    "import { valueA } from './cycle-a.mjs'; export const valueB = 'B'; export const viaA = () => valueA;\n",
  );

  const sameA = await import(pathToFileURL(join(temp, 'same-a.mjs')).href);
  const sameB = await import(pathToFileURL(join(temp, 'same-b.mjs')).href);
  const identityPath = pathToFileURL(join(temp, 'identity.mjs')).href;
  const identityDuplicate = await import(`${identityPath}?copy=1`);
  assert.equal(sameA.identity, sameB.identity);
  assert.notEqual(sameA.identity, identityDuplicate.identity);

  const cycleA = await import(pathToFileURL(join(temp, 'cycle-a.mjs')).href);
  const cycleB = await import(pathToFileURL(join(temp, 'cycle-b.mjs')).href);
  assert.equal(cycleA.viaB(), 'B');
  assert.equal(cycleB.viaA(), 'A');

  server = createServer((request, response) => {
    if (request.url === '/alias/entry.mjs') {
      response.writeHead(302, { Location: '/cdn/v2/entry.mjs' });
      response.end();
      return;
    }
    if (request.url === '/cdn/v2/entry.mjs') {
      response.writeHead(200, { 'Content-Type': 'application/javascript' });
      response.end("import { answer } from './dep.mjs'; export { answer };\n");
      return;
    }
    if (request.url === '/cdn/v2/dep.mjs') {
      response.writeHead(200, { 'Content-Type': 'application/javascript' });
      response.end('export const answer = 42;\n');
      return;
    }
    response.writeHead(404, { 'Content-Type': 'text/plain' });
    response.end('not found');
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const address = server.address();
  const requestUrl = `http://127.0.0.1:${address.port}/alias/entry.mjs`;
  const entryResponse = await fetch(requestUrl);
  const entrySource = await entryResponse.text();
  assert.match(entrySource, /from ['"]\.\/dep\.mjs['"]/);
  const specifier = './dep.mjs';
  const resolvedFromResponse = new URL(specifier, entryResponse.url).href;
  const resolvedFromRequest = new URL(specifier, requestUrl).href;
  const responseBaseStatus = (await fetch(resolvedFromResponse)).status;
  const requestBaseStatus = (await fetch(resolvedFromRequest)).status;
  assert.equal(entryResponse.status, 200);
  assert.equal(responseBaseStatus, 200);
  assert.equal(requestBaseStatus, 404);

  console.log(
    JSON.stringify(
      {
        redirect_relative_import: {
          request_url: requestUrl,
          final_response_url: entryResponse.url,
          relative_specifier: specifier,
          resolved_against_final_response: resolvedFromResponse,
          final_base_status: responseBaseStatus,
          resolved_against_initial_request: resolvedFromRequest,
          initial_base_status: requestBaseStatus,
          entry_source_read_from_final_response: true,
        },
        module_cycles: {
          two_node_cycle_loaded: true,
          live_binding_from_a_to_b: cycleA.viaB(),
          live_binding_from_b_to_a: cycleB.viaA(),
        },
        module_url_identity: {
          same_dependency_url_is_shared: sameA.identity === sameB.identity,
          same_file_with_distinct_query_is_distinct: sameA.identity !== identityDuplicate.identity,
        },
        measurement_boundary:
          'Node local fetch/URL resolution and file-module runtime only; not a browser WebView or React package test',
      },
      null,
      2,
    ),
  );
} finally {
  if (server?.listening) {
    await new Promise((resolve, reject) => {
      server.close((error) => (error ? reject(error) : resolve()));
    });
  }
  await rm(temp, { recursive: true, force: true });
}
