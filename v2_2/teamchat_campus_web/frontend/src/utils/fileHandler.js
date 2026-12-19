import { TEACHER_MODE } from "../teacherMode";

// File size limit in bytes (50 MiB)
const MAX_FILE_SIZE = 50 * 1024 * 1024;

// Allowed file types
const ALLOWED_IMAGE_TYPES = ['image/jpeg', 'image/jpg', 'image/png', 'image/gif', 'image/webp'];
const ALLOWED_DOCUMENT_TYPES = [
  'application/pdf',
  'application/msword',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'application/vnd.ms-excel',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  'text/plain',
  'text/csv'
];
const DOWNLOAD_ONLY_TYPES = ['image/svg+xml', 'application/zip', 'application/x-zip', 'application/x-zip-compressed'];
const ALLOWED_TYPES = [...ALLOWED_IMAGE_TYPES, ...ALLOWED_DOCUMENT_TYPES, ...DOWNLOAD_ONLY_TYPES];
const PRESENTATION_TYPES = [
  'application/vnd.ms-powerpoint',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation'
];
// Generic MIME exceptions apply only to the matching native filename suffix.
// The server also validates the actual uploaded circuit or OOXML package.
const LOGISIM_CIRCUIT_TYPES = ['application/xml', 'text/xml', 'application/octet-stream', 'text/plain', ''];
const PPTX_CONTAINER_TYPES = ['application/zip', 'application/x-zip-compressed', 'application/octet-stream', 'application/wps-office.pptx', ''];

const SHARED_FILE_INPUT_ACCEPT = 'image/*,.pdf,.doc,.docx,.xls,.xlsx,.txt,.csv,.svg,.zip,application/zip,application/x-zip,application/x-zip-compressed';
export const FILE_INPUT_ACCEPT = SHARED_FILE_INPUT_ACCEPT + (TEACHER_MODE ? ',.ppt,.pptx,.circ' : '');

// Format file size for display
export const formatFileSize = (bytes) => {
  if (bytes === 0) return '0 Bytes';

  const k = 1024;
  const sizes = ['Bytes', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));

  return Math.round((bytes / Math.pow(k, i)) * 100) / 100 + ' ' + sizes[i];
};

// Validate file type and size
export const validateFile = (file) => {
  const errors = [];

  if (!file) {
    errors.push('No file selected');
    return { valid: false, errors };
  }

  if (file.size > MAX_FILE_SIZE) {
    errors.push(`File size exceeds 50MiB limit. Current size: ${formatFileSize(file.size)}`);
  }

  const mimeType = String(file.type || '').toLowerCase().split(';')[0].trim();
  const extension = getFileExtension(file.name || '');
  const binaryDownload = (!mimeType || mimeType === 'application/octet-stream') && /\.(?:svg|zip)$/i.test(file.name || '');
  const allowedType = TEACHER_MODE
    ? extension === 'circ'
      ? LOGISIM_CIRCUIT_TYPES.includes(mimeType)
      : ALLOWED_TYPES.includes(mimeType) || binaryDownload || PRESENTATION_TYPES.includes(mimeType) ||
        (extension === 'pptx' && PPTX_CONTAINER_TYPES.includes(mimeType))
    : ALLOWED_TYPES.includes(mimeType) || binaryDownload;
  if (!allowedType) {
    errors.push(TEACHER_MODE
      ? 'File type not allowed. Allowed types: images, PDFs, common documents, SVG artwork, ZIP archives, presentations, and Logisim .circ files'
      : 'File type not allowed. Allowed types: images, PDFs, common documents, SVG artwork, and ZIP archives');
  }

  return {
    valid: errors.length === 0,
    errors
  };
};

export const isImageType = (mimeType) => {
  if (!mimeType) return false;
  const normalized = mimeType.split(';', 1)[0].trim().toLowerCase();
  return normalized !== 'image/svg+xml' && (normalized.startsWith('image/') || ALLOWED_IMAGE_TYPES.includes(normalized));
};

const isDataUrl = (url) => typeof url === 'string' && url.startsWith('data:');

const isHttpUrl = (url) =>
  typeof url === 'string' && (url.startsWith('http://') || url.startsWith('https://'));

const isSameOrigin = (url) => {
  try {
    return new URL(url, window.location.href).origin === window.location.origin;
  } catch (error) {
    return false;
  }
};

export const resolveAttachmentUrl = (url, apiBase) => {
  if (!url) return '';
  if (isDataUrl(url) || isHttpUrl(url)) return url;
  let origin = window.location.origin;
  try {
    origin = new URL(apiBase, window.location.href).origin;
  } catch (error) {
    origin = window.location.origin;
  }
  if (url.startsWith('/')) return `${origin}${url}`;
  return `${origin}/${url}`;
};

export const downloadAttachment = (url, filename, apiBase) => {
  const resolvedUrl = resolveAttachmentUrl(url, apiBase);
  if (!resolvedUrl) return;
  const link = document.createElement('a');
  link.href = resolvedUrl;
  if (filename && (isDataUrl(resolvedUrl) || isSameOrigin(resolvedUrl))) {
    link.download = filename;
  }
  link.rel = 'noopener';
  link.target = '_blank';
  document.body.appendChild(link);
  link.click();
  link.remove();
};

export const buildAttachmentFromUpload = (fileMeta) => {
  if (!fileMeta) return null;
  const mimeType = fileMeta.type || fileMeta.mimeType || '';
  const size = typeof fileMeta.size === 'number' ? formatFileSize(fileMeta.size) : fileMeta.size;
  return {
    id: fileMeta.id,
    name: fileMeta.name || fileMeta.filename || 'file',
    size: size || '',
    url: fileMeta.url || '',
    type: isImageType(mimeType) ? 'image' : 'file',
    mimeType,
    filename: fileMeta.filename || '',
  };
};

// Get file extension
export const getFileExtension = (filename) => {
  const parts = filename.split('.');
  return parts.length > 1 ? parts[parts.length - 1].toLowerCase() : '';
};

// Get file icon based on type
export const getFileIcon = (filename) => {
  const ext = getFileExtension(filename);

  const iconMap = {
    pdf: 'PDF',
    doc: 'DOC',
    docx: 'DOC',
    xls: 'XLS',
    xlsx: 'XLS',
    ...(TEACHER_MODE ? { ppt: 'PPT', pptx: 'PPT' } : {}),
    txt: 'TXT',
    csv: 'CSV',
    jpg: 'IMG',
    jpeg: 'IMG',
    png: 'IMG',
    gif: 'IMG',
    webp: 'IMG'
  };

  return iconMap[ext] || 'FILE';
};

// Check localStorage capacity
export const checkStorageCapacity = () => {
  try {
    const total = 50 * 1024 * 1024; // Approximate 5MB localStorage limit
    let used = 0;

    for (let key in localStorage) {
      if (localStorage.hasOwnProperty(key)) {
        used += localStorage[key].length + key.length;
      }
    }

    const usedMB = used / (1024 * 1024);
    const totalMB = total / (1024 * 1024);
    const percentage = (used / total) * 100;

    return {
      used: usedMB.toFixed(2),
      total: totalMB.toFixed(2),
      percentage: percentage.toFixed(1),
      warning: percentage > 80
    };
  } catch (error) {
    return {
      used: 0,
      total: 5,
      percentage: 0,
      warning: false,
      error: error.message
    };
  }
};
