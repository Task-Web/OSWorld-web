"""Opaque owner-issued downloads of an immutable photograph selection.

This is separate from visitor gallery permissions. Original bytes never change;
web-size JPEGs are generated on demand and never upscale the source photograph.
"""
import copy
import hashlib
import html
import io
from pathlib import Path
import re
import secrets
import tempfile
import zipfile
from PIL import Image, ImageCms, ImageOps


class DeliveryFileError(ValueError):
    def __init__(self, message, status_code=409):
        super().__init__(message)
        self.status_code = status_code


def issue(db, identity, delivery_id, origin, created_at):
    from urllib.parse import urlsplit
    parsed = urlsplit(origin)
    if parsed.scheme not in {'http', 'https'} or not parsed.netloc or parsed.username or parsed.password or parsed.path not in {'', '/'} or parsed.query or parsed.fragment:
        raise DeliveryFileError('A trusted download origin is required', 400)
    token = secrets.token_urlsafe(32)
    db.execute('CREATE TABLE IF NOT EXISTS gallery_delivery_capabilities (token_hash TEXT PRIMARY KEY, identity TEXT NOT NULL, delivery_id TEXT NOT NULL, created_at TEXT NOT NULL)')
    db.execute('INSERT INTO gallery_delivery_capabilities VALUES (?,?,?,?)',
               (hashlib.sha256(token.encode()).hexdigest(), identity, delivery_id, created_at))
    return origin.rstrip('/') + '/client/downloads/' + token


def lookup(db, token):
    if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        return None
    db.execute('CREATE TABLE IF NOT EXISTS gallery_delivery_capabilities (token_hash TEXT PRIMARY KEY, identity TEXT NOT NULL, delivery_id TEXT NOT NULL, created_at TEXT NOT NULL)')
    row = db.execute('SELECT identity,delivery_id FROM gallery_delivery_capabilities WHERE token_hash=?',
                     (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    return tuple(row) if row else None


def _digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def snapshot(assets, path_for_asset):
    rows = []
    for asset in assets:
        path = path_for_asset(asset)
        if not path.is_file():
            raise DeliveryFileError('A selected photograph is unavailable')
        try:
            with Image.open(path) as image:
                image.load()
                width, height = ImageOps.exif_transpose(image).size
                fmt = image.format
        except (OSError, ValueError) as error:
            raise DeliveryFileError('A selected photograph cannot be decoded') from error
        rows.append({'asset_id': asset['id'], 'path': '/media/' + asset['path'].removeprefix('/media/'),
                     'filename': Path(asset.get('filename') or path.name).name,
                     'sha256': _digest(path), 'width': width, 'height': height,
                     'format': fmt, 'set_id': asset.get('set_id'),
                     'watermark_snapshot': copy.deepcopy(asset.get('watermark_snapshot'))})
    return rows


def _path(row, data):
    value = row.get('path')
    if not isinstance(value, str) or not value.startswith('/media/'):
        raise DeliveryFileError('A delivery photograph is unavailable')
    relative = value.removeprefix('/media/')
    candidate = Path(data) / relative
    # Reject aliases, including symlinks staying inside DATA: snapshots bind paths.
    if not relative or '\\' in relative or any(x in {'..', '.'} for x in relative.split('/')):
        raise DeliveryFileError('A delivery photograph is unavailable')
    root = Path(data).resolve()
    try:
        path = candidate.resolve(strict=True)
        path.relative_to(root)
        current = candidate
        while current != Path(data):
            if current.is_symlink():
                raise DeliveryFileError('A delivery photograph is unavailable')
            current = current.parent
        if not path.is_file():
            raise OSError('Not a photograph')
    except (OSError, ValueError) as error:
        raise DeliveryFileError('A delivery photograph is unavailable') from error
    if not re.fullmatch('[a-f0-9]{64}', str(row.get('sha256', ''))) or _digest(path) != row['sha256']:
        raise DeliveryFileError('A delivery photograph has changed; ask the studio for a new link')
    return path


def _web_image(path, bound, watermark=None):
    with Image.open(path) as source:
        source.load()
        image = ImageOps.exif_transpose(source)
        profile = source.info.get('icc_profile')
        srgb = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))
        if profile:
            try:
                image = ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(profile)), srgb, outputMode='RGBA' if 'A' in image.getbands() else 'RGB')
            except (OSError, ValueError, ImageCms.PyCMSError) as error:
                raise DeliveryFileError('A photograph has an unsupported color profile') from error
        # Untagged photos are interpreted as sRGB. Alpha flattens onto white.
        if 'A' in image.getbands() or image.mode == 'P' and 'transparency' in image.info:
            rgba = image.convert('RGBA')
            image = Image.alpha_composite(Image.new('RGBA', rgba.size, 'white'), rgba).convert('RGB')
        else:
            image = image.convert('RGB')
        image.thumbnail((bound, bound), Image.Resampling.LANCZOS)
        if watermark:
            import watermarks
            image = watermarks.apply(image, watermark).convert('RGB')
        output = io.BytesIO()
        image.save(output, 'JPEG', quality=95, icc_profile=srgb.tobytes())
        return output.getvalue()


def archive(delivery, data):
    rows = delivery.get('assets')
    if not isinstance(rows, list) or not rows:
        raise DeliveryFileError('This delivery has no photographs')
    size = delivery.get('size', 'original')
    if not isinstance(size, str) or size not in {'original', '3600', '2048', '1024', '640'}:
        raise DeliveryFileError('The delivery size is unavailable')
    # Complete preflight before any response; there is no mutable-library fallback.
    paths = [_path(row, data) for row in rows]
    output = tempfile.TemporaryFile(mode='w+b')
    used = set()
    try:
        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_STORED) as zipped:
            for index, (row, path) in enumerate(zip(rows, paths)):
                name = Path(str(row.get('filename') or path.name).replace('\\', '_')).name
                if name in {'', '.', '..'}:
                    name = 'photograph-' + str(index + 1) + path.suffix
                if size != 'original':
                    name = Path(name).stem + '.jpg'
                stem, suffix = Path(name).stem, Path(name).suffix
                counter = 2
                while name.casefold() in used:
                    name = f'{stem}-{counter}{suffix}'
                    counter += 1
                used.add(name.casefold())
                if size == 'original':
                    # Hash the same bytes that enter the archive to close TOCTOU.
                    digest = hashlib.sha256()
                    with path.open('rb') as source, zipped.open(name, 'w') as target:
                        for block in iter(lambda: source.read(1024 * 1024), b''):
                            digest.update(block)
                            target.write(block)
                    if digest.hexdigest() != row['sha256']:
                        raise DeliveryFileError('A delivery photograph changed during download')
                else:
                    zipped.writestr(name, _web_image(path, int(size)))
                    if _digest(path) != row['sha256']:
                        raise DeliveryFileError('A delivery photograph changed during download')
        output.seek(0)
        return output
    except Exception:
        output.close()
        raise


def preview(delivery, index, data):
    rows=delivery.get('assets',[])
    if not isinstance(index,int) or isinstance(index,bool) or index<0 or index>=len(rows):
        raise DeliveryFileError('Photograph not found',404)
    row=rows[index];path=_path(row,data)
    result=_web_image(path,1600,row.get('watermark_snapshot'))
    if _digest(path)!=row['sha256']:
        raise DeliveryFileError('A delivery photograph changed during preview')
    return result


def landing(delivery, brand, token):
    escape=html.escape
    name=escape(str(delivery.get('name') or 'Your photographs'))
    rows=delivery.get('assets',[]);count=len(rows)
    quick=delivery.get('delivery_type')=='quick_share'
    enabled=delivery.get('download_enabled',True)
    size=delivery.get('size','original')
    description='Original resolution' if size=='original' else escape(str(size))+' px, longest edge'
    button=(f'<a class="button" href="/api/client/downloads/{escape(token)}/archive">Download Photos</a>') if enabled else ''
    photos=''
    if quick:
        photos='<div class="photos">'+''.join(f'<figure><img loading="lazy" src="/api/client/downloads/{escape(token)}/photos/{index}" alt="{escape(str(row["filename"]))}"><figcaption>{escape(str(row["filename"]))}</figcaption></figure>' for index,row in enumerate(rows))+'</div>'
        if not enabled:description='View only'
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name}</title><style>body{{margin:0;background:#f8f7f5;color:#35342f;font:16px Arial,sans-serif}}main{{max-width:1100px;margin:7vh auto;text-align:center;padding:40px}}.brand{{font-size:14px;letter-spacing:.16em;text-transform:uppercase}}h1{{font:42px Georgia,serif;margin:50px 0 20px}}p{{line-height:1.7;color:#65635e}}.button{{display:inline-block;margin:25px;padding:15px 32px;background:#242923;color:#fff;text-decoration:none}}small{{display:block;color:#777}}.photos{{columns:2;column-gap:20px;margin:40px auto}}figure{{margin:0 0 20px;break-inside:avoid}}img{{display:block;width:100%;height:auto}}figcaption{{font-size:12px;color:#888;padding:8px}}@media(max-width:640px){{main{{padding:20px}}.photos{{columns:1}}}}</style><main><div class="brand">{escape(str(brand))}</div><h1>{name}</h1><p>{count} photographs · {description}</p>{button}{photos}<small>Keep this private link for your own use.</small></main></html>'''
