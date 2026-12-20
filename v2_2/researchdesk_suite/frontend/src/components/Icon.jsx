import React from 'react';
import './Icon.css';

const iconMap = {
  back: [
    <path key="1" d="M15 18l-6-6 6-6" />,
    <path key="2" d="M9 12h12" />
  ],
  forward: [
    <path key="1" d="M9 18l6-6-6-6" />,
    <path key="2" d="M15 12H3" />
  ],
  search: [
    <circle key="1" cx="11" cy="11" r="7" />,
    <path key="2" d="M20 20l-3.5-3.5" />
  ],
  help: [
    <circle key="1" cx="12" cy="12" r="9" />,
    <path key="2" d="M9.5 9a2.5 2.5 0 1 1 3.4 2.3c-.9.4-1.4 1-1.4 2v.7" />,
    <circle key="3" cx="12" cy="17.5" r="0.8" fill="currentColor" stroke="none" />
  ],
  home: [
    <path key="1" d="M3 11l9-7 9 7" />,
    <path key="2" d="M5 10v9h5v-5h4v5h5v-9" />
  ],
  message: [
    <path key="1" d="M4 5h16v11H7l-3 3V5z" />
  ],
  bell: [
    <path key="1" d="M18 8a6 6 0 1 0-12 0c0 6-2 7-2 7h16s-2-1-2-7" />,
    <path key="2" d="M9.5 18a2.5 2.5 0 0 0 5 0" />
  ],
  file: [
    <path key="1" d="M6 3h8l4 4v14H6z" />,
    <path key="2" d="M14 3v4h4" />
  ],
  more: [
    <circle key="1" cx="6" cy="12" r="1.5" fill="currentColor" stroke="none" />,
    <circle key="2" cx="12" cy="12" r="1.5" fill="currentColor" stroke="none" />,
    <circle key="3" cx="18" cy="12" r="1.5" fill="currentColor" stroke="none" />
  ],
  headset: [
    <path key="1" d="M4 13a8 8 0 0 1 16 0v5a2 2 0 0 1-2 2h-2v-6h4" />,
    <path key="2" d="M4 13v5a2 2 0 0 0 2 2h2v-6H4" />
  ],
  users: [
    <path key="1" d="M17 21v-2a4 4 0 0 0-4-4H7a4 4 0 0 0-4 4v2" />,
    <circle key="2" cx="12" cy="7" r="4" />
  ],
  star: [
    <path key="1" d="M12 3l3 6 6 .9-4.4 4.2 1 6-5.6-3-5.6 3 1-6L3 9.9 9 9z" />
  ],
  lock: [
    <rect key="1" x="5" y="11" width="14" height="10" rx="2" />,
    <path key="2" d="M8 11V8a4 4 0 0 1 8 0v3" />
  ],
  pin: [
    <path key="1" d="M8 4h8l-2 6v4H10v-4z" />,
    <path key="2" d="M12 18v3" />
  ],
  sliders: [
    <path key="1" d="M4 6h16" />,
    <path key="2" d="M4 12h16" />,
    <path key="3" d="M4 18h16" />,
    <circle key="4" cx="9" cy="6" r="2" fill="currentColor" stroke="none" />,
    <circle key="5" cx="15" cy="12" r="2" fill="currentColor" stroke="none" />,
    <circle key="6" cx="7" cy="18" r="2" fill="currentColor" stroke="none" />
  ],
  phone: [
    <path key="1" d="M22 16.9v3a2 2 0 0 1-2.2 2 19.9 19.9 0 0 1-8.7-3.1 19.5 19.5 0 0 1-6-6A19.9 19.9 0 0 1 2 4.2 2 2 0 0 1 4 2h3a2 2 0 0 1 2 1.7c.1.7.2 1.4.4 2.1a2 2 0 0 1-.5 2.1L7.6 9.6a16 16 0 0 0 6.8 6.8l1.7-1.3a2 2 0 0 1 2.1-.5c.7.2 1.4.3 2.1.4a2 2 0 0 1 1.7 2z" />
  ],
  video: [
    <rect key="1" x="3" y="5" width="13" height="14" rx="2" />,
    <path key="2" d="M16 9l6-4v14l-6-4z" />
  ],
  plus: [
    <path key="1" d="M12 5v14" />,
    <path key="2" d="M5 12h14" />
  ],
  pencil: [
    <path key="1" d="M4 20l4-1 9-9-3-3-9 9-1 4z" />,
    <path key="2" d="M12 6l3 3" />
  ],
  link: [
    <path key="1" d="M10 13a5 5 0 0 1 0-7l2-2a5 5 0 1 1 7 7l-1 1" />,
    <path key="2" d="M14 11a5 5 0 0 1 0 7l-2 2a5 5 0 1 1-7-7l1-1" />
  ],
  code: [
    <path key="1" d="M8 9l-4 3 4 3" />,
    <path key="2" d="M16 9l4 3-4 3" />
  ],
  paperclip: [
    <path key="1" d="M21 12.5v5a5.5 5.5 0 0 1-11 0V6a3.5 3.5 0 0 1 7 0v10.5a1.5 1.5 0 0 1-3 0V7" />
  ],
  smile: [
    <circle key="1" cx="12" cy="12" r="9" />,
    <circle key="2" cx="9" cy="10" r="1" fill="currentColor" stroke="none" />,
    <circle key="3" cx="15" cy="10" r="1" fill="currentColor" stroke="none" />,
    <path key="4" d="M8.5 14.5a5 5 0 0 0 7 0" />
  ],
  send: [
    <path key="1" d="M22 2L11 13" />,
    <path key="2" d="M22 2l-7 20-4-9-9-4z" />
  ],
  download: [
    <path key="1" d="M12 3v12" />,
    <path key="2" d="M7 11l5 5 5-5" />,
    <path key="3" d="M5 21h14" />
  ],
  reply: [
    <path key="1" d="M9 5l-6 6 6 6" />,
    <path key="2" d="M3 11h8a6 6 0 0 1 6 6v2" />
  ],
  share: [
    <path key="1" d="M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7" />,
    <path key="2" d="M12 3v12" />,
    <path key="3" d="M7 8l5-5 5 5" />
  ],
  edit: [
    <path key="1" d="M4 20l4-1 9-9-3-3-9 9-1 4z" />,
    <path key="2" d="M12 6l3 3" />
  ],
  trash: [
    <path key="1" d="M3 6h18" />,
    <path key="2" d="M8 6V4h8v2" />,
    <path key="3" d="M6 6l1 14h10l1-14" />
  ],
  copy: [
    <rect key="1" x="9" y="9" width="10" height="12" rx="2" />,
    <rect key="2" x="5" y="3" width="10" height="12" rx="2" />
  ],
  close: [
    <path key="1" d="M6 6l12 12" />,
    <path key="2" d="M6 18L18 6" />
  ],
  chevronDown: [
    <path key="1" d="M6 9l6 6 6-6" />
  ]
};

function Icon({ name, size = 18, className = '', title }) {
  const paths = iconMap[name];
  if (!paths) {
    return null;
  }

  return (
    <span className={`icon ${className}`} aria-hidden={title ? 'false' : 'true'}>
      <svg
        viewBox="0 0 24 24"
        width={size}
        height={size}
        stroke="currentColor"
        fill="none"
        strokeWidth="1.7"
        strokeLinecap="round"
        strokeLinejoin="round"
        role={title ? 'img' : 'presentation'}
        aria-label={title}
      >
        {paths}
      </svg>
    </span>
  );
}

export default Icon;
