
import React from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import Sidebar from './Sidebar';
import ThreadPanel from './ThreadPanel';
import WorkspaceRail from './WorkspaceRail';
import TopNav from './TopNav';
import { useApp } from '../context/AppContext';
import './MainLayout.css';

function MainLayout() {
  const { activeThread } = useApp();
  const location = useLocation();
  const hideThreadPanel = location.pathname.startsWith('/threads');

  return (
    <div className="main-layout">
      <TopNav />
      <div className="main-body">
        <WorkspaceRail />
        <Sidebar />
        <div className="content-shell">
          <div className="content-area">
            <Outlet />
          </div>
          {!hideThreadPanel && activeThread && <ThreadPanel key={activeThread} />}
        </div>
      </div>
    </div>
  );
}

export default MainLayout;
