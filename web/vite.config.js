import fs from 'node:fs';
import path from 'node:path';
import { defineConfig } from 'vite';

// Vite's dev server only knows public files that existed when it started; the pipeline keeps
// regenerating public/data, so serve that folder straight from disk.
const TYPES = {
  '.json': 'application/json', '.jpg': 'image/jpeg', '.png': 'image/png', '.glb': 'model/gltf-binary',
  '.bin': 'application/octet-stream', '.u16': 'application/octet-stream',
};

function liveData() {
  const root = path.resolve('public/data');
  return {
    name: 'live-data',
    configureServer(server) {
      server.middlewares.use('/data', (req, res, next) => {
        const rel = decodeURIComponent((req.url || '').split('?')[0]);
        const file = path.join(root, rel);
        if (!file.startsWith(root)) return next();
        fs.stat(file, (err, st) => {
          if (err || !st.isFile()) { res.statusCode = 404; res.end('not found'); return; }
          res.setHeader('Content-Type', TYPES[path.extname(file)] || 'application/octet-stream');
          res.setHeader('Content-Length', st.size);
          res.setHeader('Cache-Control', 'no-cache');
          fs.createReadStream(file).pipe(res);
        });
      });
    },
  };
}

// Dev-only: lets the page save canvas captures (README screenshots / GIF frames) into docs/media.
// POST /__capture?name=<file.jpg|png> with the image bytes as the body.
function captureEndpoint() {
  const out = path.resolve('../docs/media');
  return {
    name: 'capture-endpoint',
    configureServer(server) {
      server.middlewares.use('/__capture', (req, res) => {
        const name = new URL(req.url, 'http://x').searchParams.get('name') || '';
        if (req.method !== 'POST' || !/^[\w\-/]+\.(jpg|png)$/.test(name) || name.includes('..')) {
          res.statusCode = 400; res.end('bad request'); return;
        }
        const file = path.join(out, name);
        fs.mkdirSync(path.dirname(file), { recursive: true });
        const chunks = [];
        req.on('data', (c) => chunks.push(c));
        req.on('end', () => { fs.writeFileSync(file, Buffer.concat(chunks)); res.end('ok'); });
      });
    },
  };
}

export default defineConfig({ plugins: [liveData(), captureEndpoint()] });
