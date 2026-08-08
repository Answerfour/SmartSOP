/**
 * SmartSOP 前端静态服务器
 * 服务 Vite 构建产物（dist/），未匹配路径回退到 index.html（SPA）
 * 开发调试请直接使用 `npm run dev`（Vite Dev Server）
 */
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = 3000;
const DIST = path.join(__dirname, 'dist');
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
};

function sendFile(res, filePath) {
  fs.readFile(filePath, (err, data) => {
    if (err) {
      res.writeHead(404);
      res.end('Not found');
      return;
    }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(filePath)] || 'application/octet-stream' });
    res.end(data);
  });
}

http.createServer((req, res) => {
  // 去掉查询串，防止路径穿越
  const urlPath = decodeURIComponent(req.url.split('?')[0]);
  const filePath = path.normalize(path.join(DIST, urlPath === '/' ? 'index.html' : urlPath));

  // 安全校验：必须位于 dist 目录内
  if (!filePath.startsWith(DIST)) {
    res.writeHead(403);
    res.end('Forbidden');
    return;
  }

  fs.stat(filePath, (err, stat) => {
    if (!err && stat.isFile()) {
      sendFile(res, filePath);
    } else {
      // SPA 回退：未匹配的静态路径返回 index.html
      sendFile(res, path.join(DIST, 'index.html'));
    }
  });
}).listen(PORT, () => {
  console.log(`SmartSOP frontend serving ${DIST} at http://localhost:${PORT}`);
  console.log('提示：若 dist/ 不存在，请先执行 npm run build');
});
