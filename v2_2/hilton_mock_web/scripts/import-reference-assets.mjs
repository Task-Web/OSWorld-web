import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';

const root = process.cwd();
const bundles = JSON.parse(await fs.readFile(path.join(root, 'references/asset-bundles.json'), 'utf8'));
const images = JSON.parse(await fs.readFile(path.join(root, 'references/gallery-images.json'), 'utf8'));
const output = path.join(root, 'public/reference-assets');
await fs.mkdir(output, { recursive: true });
const seen = new Map();
for (const bundle of bundles) for (const asset of bundle.assets) {
  if (seen.has(asset.url)) continue;
  const bytes = await fs.readFile(asset.path);
  const sha256 = crypto.createHash('sha256').update(bytes).digest('hex');
  const file = `${sha256.slice(0,20)}${path.extname(asset.path)}`;
  const dest = asset.kind === 'stylesheet' ? path.join(root, 'references', file) : path.join(output, file);
  await fs.writeFile(dest, bytes);
  seen.set(asset.url, { ...asset, path: path.relative(root, dest), sha256, bytes: bytes.length, page: bundle.page });
}
await fs.writeFile(path.join(root,'references/asset-manifest.json'), JSON.stringify([...seen.values()],null,2));
const matching = (url) => seen.get(url) || [...seen.values()].find(a => a.url.split('?')[0] === url.split('?')[0]);
const galleryCandidates = images.flatMap(image => {
  const file = matching(image.url);
  return file && file.kind === 'image' && /Exterior|Room|Bedroom|Suite|bar|lounge|breakfast|reception|bathroom/i.test(image.alt)
    ? [{alt:image.alt,src:'/'+file.path.replace(/^public\//,'')}] : [];
});
const gallery = [...new Map(galleryCandidates.map(image => [image.src, image])).values()];
await fs.writeFile(path.join(output,'gallery.json'),JSON.stringify(gallery,null,2));
console.log(JSON.stringify({unique:seen.size,gallery:gallery.length,totalBytes:[...seen.values()].reduce((n,a)=>n+a.bytes,0)}));
