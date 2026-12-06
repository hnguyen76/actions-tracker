"""The public worker must only make current, versioned static assets immutable."""

import json
import subprocess

import pandas as pd

from actions_tracker.build_site import build_site


def test_worker_caches_only_current_versioned_assets_and_keeps_research_private(tmp_path):
    site = tmp_path / "site"
    build_site({"Research_Journal": pd.DataFrame([{"title": "private entry"}])}, [], site, None, "t")
    version = json.loads((site / "data-version.json").read_text())["site_version"]
    module = tmp_path / "worker.mjs"
    module.write_text((site / "_worker.js").read_text())
    script = r'''
      import assert from 'node:assert/strict';
      import { pathToFileURL } from 'node:url';
      const worker = (await import(pathToFileURL(process.argv[1]))).default;
      const version = process.argv[2], base = 'https://example.test';
      let fallback = false;
      const env = { ASSETS: { async fetch(request) {
        const path = new URL(request.url).pathname;
        const type = fallback ? 'text/html' : path.endsWith('.css') ? 'text/css' : 'application/javascript';
        return new Response('asset', { headers: { 'content-type': type,
          'cache-control': 'public, max-age=0, must-revalidate' } });
      } } };
      async function cache(path) {
        const result = await worker.fetch(new Request(base + path), env);
        return result.headers.get('cache-control');
      }
      const immutable = 'public, max-age=31536000, immutable';
      const ordinary = 'public, max-age=0, must-revalidate';
      assert.equal(await cache('/scoreboard.js?v=' + version), immutable);
      assert.equal(await cache('/dashboard.css?v=' + version), immutable);
      assert.equal(await cache('/scoreboard.js'), ordinary);
      assert.equal(await cache('/scoreboard.js?v=0000000000'), ordinary);
      assert.equal(await cache('/missing.js?v=' + version), ordinary);
      assert.equal(await cache('/data-version.json?v=' + version), ordinary);
      assert.equal(await cache('/?v=' + version), ordinary);
      fallback = true;
      assert.equal(await cache('/scoreboard.js?v=' + version), ordinary);
      const denied = await worker.fetch(new Request(base + '/api/research', {
        method:'POST', body: JSON.stringify({pin:'invalid'}) }), env);
      assert.equal(denied.status, 401);
      assert.equal(denied.headers.get('cache-control'), 'no-store, private');
      assert.ok(!(await denied.text()).includes('private entry'));
      const authorized = await worker.fetch(new Request(base + '/api/research', {
        method:'POST', body: JSON.stringify({pin:'2014'}) }), env);
      assert.equal(authorized.headers.get('cache-control'), 'no-store, private');
      assert.match(await authorized.text(), /private entry/);
    '''
    subprocess.run(["node", "--input-type=module", "-e", script, str(module), version], check=True)
