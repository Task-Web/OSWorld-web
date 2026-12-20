import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import './index.css';
import App from './App.jsx';
import StudioApp from './studio/StudioApp.jsx';
import {getConfig} from './apiClient';
async function start() {
  try {
    const config=await getConfig();
    globalThis.__STREAMVIEW_SITE=config.site;
    const studio=config.site==='studio' || window.location.pathname.startsWith('/studio') || window.location.hostname.startsWith('studio.');
    document.title=studio?'YouTube Studio':'YouTube';
    const Root=studio?StudioApp:App;
    createRoot(document.getElementById('root')).render(<StrictMode><Root/></StrictMode>);
  } catch(error) {
    document.getElementById('root').textContent=`Unable to load YouTube: ${error.message}. Reload to retry.`;
  }
}
start();
