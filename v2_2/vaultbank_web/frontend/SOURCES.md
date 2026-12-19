# Font sources

Inter is provided by `@fontsource-variable/inter` **5.3.1**, pinned in package.json and package-lock.json. Upstream: https://github.com/rsms/inter; package: https://www.npmjs.com/package/@fontsource-variable/inter.

Copyright 2016 The Inter Project Authors. License: **SIL Open Font License 1.1**. The complete unmodified package license is distributed at public/fonts/OFL.txt and /fonts/OFL.txt in the built site.

The Latin variable normal and italic WOFF2 files are resolved from the pinned package at build time and emitted into the local Vite assets directory. The existing Inter family name and 100–900 weight range are retained. No CDN or system-installed font is required for these Latin UI styles. Font files are unmodified; the existing system fallback stack remains for characters outside this subset.
