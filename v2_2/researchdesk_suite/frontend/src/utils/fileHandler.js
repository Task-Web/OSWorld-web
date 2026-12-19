
// File size limit in bytes (50MB)
const MAX_FILE_SIZE = 50 * 1024 * 1024;

// Allowed file types
const ALLOWED_IMAGE_TYPES = ['image/jpeg', 'image/jpg', 'image/png', 'image/gif', 'image/webp'];
const ALLOWED_DOCUMENT_TYPES = [
  'application/pdf',
  'application/msword',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'application/vnd.ms-excel',
  'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  'application/wps-office.xlsx',
  'application/wps-office.xls',
  'application/wps-office.docx',
  'application/wps-office.doc',
  'application/wps-office.pptx',
  'application/wps-office.ppt',
  'text/plain',
  'text/markdown',
  'application/json',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  'text/csv'
];
const ALLOWED_TYPES = [...ALLOWED_IMAGE_TYPES, ...ALLOWED_DOCUMENT_TYPES];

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
    errors.push(`File size exceeds 50MB limit. Current size: ${formatFileSize(file.size)}`);
  }

  const plainTextFile = !file.type && /\.(md|txt|csv|json)$/i.test(file.name || '');
  if (!ALLOWED_TYPES.includes(file.type) && !plainTextFile) {
    errors.push(`File type not allowed. Allowed types: images, PDFs, and common documents`);
  }

  return {
    valid: errors.length === 0,
    errors
  };
};

export const isImageType = (mimeType) => {
  if (!mimeType) return false;
  const normalized = mimeType.toLowerCase();
  return normalized.startsWith('image/') || ALLOWED_IMAGE_TYPES.includes(normalized);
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
