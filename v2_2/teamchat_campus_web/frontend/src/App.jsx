
import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AppProvider } from './context/AppContext';
import ErrorBoundary from './components/ErrorBoundary';
import MainLayout from './components/MainLayout';
import ChannelView from './components/ChannelView';
import DMView from './components/DMView';
import AllDMsPage from './components/AllDMsPage';
import ThreadsPage from './components/ThreadsPage';
import MentionsPage from './components/MentionsPage';
import DirectoriesPage from './components/DirectoriesPage';
import SearchPage from './components/SearchPage';
import ProfilePage from './components/ProfilePage';
import './App.css';

function App() {
  return (
    <ErrorBoundary>
      <BrowserRouter>
        <AppProvider>
          <Routes>
            <Route path="/" element={<MainLayout />}>
              <Route index element={<Navigate to="/channel/general" replace />} />
              <Route path="channel/:channelId" element={<ChannelView />} />
              <Route path="dm/:dmId" element={<DMView />} />
              <Route path="all-dms" element={<AllDMsPage />} />
              <Route path="threads" element={<ThreadsPage />} />
              <Route path="directories" element={<DirectoriesPage />} />
              <Route path="mentions" element={<MentionsPage />} />
              <Route path="search" element={<SearchPage />} />
              <Route path="profile" element={<ProfilePage />} />
            </Route>
          </Routes>
        </AppProvider>
      </BrowserRouter>
    </ErrorBoundary>
  );
}

export default App;
