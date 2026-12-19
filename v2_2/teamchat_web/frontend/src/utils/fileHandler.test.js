import { buildAttachmentFromUpload, isImageType, validateFile } from './fileHandler';

describe('downloadable artwork and archives', () => {
  it.each([
    ['art.svg', 'image/svg+xml'],
    ['bundle.zip', 'application/zip'],
    ['bundle.zip', 'application/x-zip'],
    ['bundle.zip', 'application/x-zip-compressed'],
    ['art.svg', ''],
    ['bundle.ZIP', 'application/octet-stream'],
  ])('accepts %s as a downloadable file', (name, type) => {
    expect(validateFile({ name, type, size: 1024 }).valid).toBe(true);
    expect(buildAttachmentFromUpload({ name, type, size: 1024 }).type).toBe('file');
  });

  it.each(['image/svg+xml', 'IMAGE/SVG+XML', 'image/svg+xml; charset=utf-8', ' image/svg+xml '])(
    'never renders SVG MIME %s inline', (mime) => {
      expect(isImageType(mime)).toBe(false);
      expect(buildAttachmentFromUpload({ type: mime }).type).toBe('file');
    },
  );

  it('keeps raster images inline and the existing 50 MiB bound', () => {
    expect(isImageType('image/png')).toBe(true);
    expect(buildAttachmentFromUpload({ type: 'image/png' }).type).toBe('image');
    expect(validateFile({ name: 'ok.zip', type: 'application/zip', size: 50 * 1024 * 1024 }).valid).toBe(true);
    expect(validateFile({ name: 'large.zip', type: 'application/zip', size: 50 * 1024 * 1024 + 1 }).valid).toBe(false);
  });

  it.each([
    ['page.html', 'text/html'],
    ['script.js', 'application/javascript'],
    ['program.bin', 'application/octet-stream'],
    ['bundle.zip', 'text/html'],
  ])('rejects unsupported %s without masking its MIME', (name, type) => {
    expect(validateFile({ name, type, size: 10 }).valid).toBe(false);
  });
});
