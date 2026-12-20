const KNOWN_HTML = /<\/?(?:a|blockquote|br|details|div|em|h[1-6]|li|ol|p|pre|script|span|strong|style|summary|table|tbody|td|th|thead|tr|ul)\b[^>]*>/i;
const NAMED = {amp:'&',AMP:'&',lt:'<',LT:'<',gt:'>',GT:'>',quot:'"',QUOT:'"',apos:"'",nbsp:'\u00a0',bull:'•',hellip:'…',ndash:'–',mdash:'—',lsquo:'‘',rsquo:'’',ldquo:'“',rdquo:'”',copy:'©',reg:'®'};

// Decode once. Browser decoding is inert: only a single character reference is
// ever passed to a detached textarea, never message markup or active content.
export function decodeMessageReferences(value) {
  let textarea;
  return String(value ?? '').replace(/&(?:#(?:x[0-9a-f]+|\d+)|[a-z][a-z0-9]+);/gi, reference => {
    if (typeof document !== 'undefined' && document.createElement) {
      textarea ||= document.createElement('textarea');
      textarea.innerHTML = reference;
      return textarea.value;
    }
    const name = reference.slice(1,-1);
    if (!name.startsWith('#')) return NAMED[name] ?? reference;
    const hexadecimal = /^#x/i.test(name);
    const point = Number.parseInt(name.slice(hexadecimal ? 2 : 1), hexadecimal ? 16 : 10);
    return point > 0 && point <= 0x10ffff && !(point >= 0xd800 && point <= 0xdfff)
      ? String.fromCodePoint(point) : '\ufffd';
  });
}

export function studioMessageText(value, bodyFormat) {
  const source = String(value ?? '');
  const format = String(bodyFormat ?? '').trim().toLowerCase();
  if (['text','plain','text/plain'].includes(format)) return source;
  if (!['html','text/html'].includes(format) && !KNOWN_HTML.test(source)) return source;
  const stripped = source
    .replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1\s*>/gi,'')
    .replace(/<br\b[^>]*>/gi,'\n')
    .replace(/<\/(?:p|div|blockquote|details|summary|li|h[1-6]|tr)\s*>/gi,'\n')
    .replace(/<[^>]*>/g,'');
  return decodeMessageReferences(stripped).trim();
}
