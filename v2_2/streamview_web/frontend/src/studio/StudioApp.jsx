import CommunityPosts from './components/CommunityPosts';
import ServiceBoundary from './components/ServiceBoundary';
import { useCallback, useEffect, useMemo, useState } from "react";
import { BrowserRouter as Router, Routes, Route, Navigate, useLocation, useNavigate } from "react-router-dom";
import { api } from "../apiClient";
import { DataProvider, useData } from "../context/DataContext";
import { getVideoId } from "./utils/metrics";
import TopBar from "./components/TopBar";
import Sidebar from "./components/Sidebar";
import Dashboard from "./components/Dashboard";
import Content from "./components/Content";
import UploadModal from "./components/UploadModal";
import VideoEdit from "./components/VideoEdit";
import Subtitles from "./components/Subtitles";
import AudioLibrary from "./components/AudioLibrary";
import Community from "./components/Community";
import Earn from "./components/Earn";
import Analytics from "./components/Analytics";
import Customization from "./components/Customization";
import Settings from "./components/Settings";
import PlaylistModal from "../components/PlaylistModal";
import PodcastModal from "../components/PodcastModal";
import LiveStreaming from "./components/LiveStreaming";

const consumeUploadIntent = () => {
  if (typeof window === "undefined") return false;
  const url = new URL(window.location.href);
  const wantsUpload = url.searchParams.get("upload");
  if (!wantsUpload) return false;
  url.searchParams.delete("upload");
  const nextUrl = `${url.pathname}${url.search}${url.hash}`;
  window.history.replaceState({}, "", nextUrl);
  return true;
};

function StudioShell() {
  const { state, data, loading, refreshState, showToast, uploadVideo } = useData();
  const location = useLocation();
  const navigate = useNavigate();
  const [isBusy, setIsBusy] = useState(false);
  const [boundary,setBoundary]=useState(null);

  // UI State
  const [isCreateMenuOpen, setIsCreateMenuOpen] = useState(false);
  const [isUploadModalOpen, setIsUploadModalOpen] = useState(false);
  const [isSettingsOpen, setIsSettingsOpen] = useState(false);
  const [isPlaylistModalOpen, setIsPlaylistModalOpen] = useState(false);
  const [isPodcastModalOpen, setIsPodcastModalOpen] = useState(false);
  const [isGoLiveModalOpen, setIsGoLiveModalOpen] = useState(false);
  const [isCreatePostModalOpen, setIsCreatePostModalOpen] = useState(false);
  const [selectedVideoId, setSelectedVideoId] = useState(null);
  const [selectedVideoTab, setSelectedVideoTab] = useState("details");
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);

  // Determine active view from URL
  const getActiveViewFromPath = (pathname) => {
    let normalizedPath = pathname;
    if (normalizedPath === "/studio") {
      normalizedPath = "/";
    } else if (normalizedPath.startsWith("/studio/")) {
      normalizedPath = normalizedPath.slice("/studio".length);
    }

    if (normalizedPath === "/" || normalizedPath === "") return "dashboard";
    if (normalizedPath.startsWith("/content")) return "content";
    if (normalizedPath.startsWith("/analytics")) return "analytics";
    if (normalizedPath.startsWith("/community")) return "community";
    if (normalizedPath.startsWith("/subtitles")) return "subtitles";
    if (normalizedPath.startsWith("/earn")) return "earn";
    if (normalizedPath.startsWith("/editing") || normalizedPath.startsWith("/customization")) return "customization";
    if (normalizedPath.startsWith("/audio-library")) return "audio-library";
    return "dashboard";
  };

  const activeView = getActiveViewFromPath(location.pathname);

  const user = data?.user || {};
  const creatorChannelId = user.channelId || user.userId || "creator-channel";
  const creatorName = (user.displayName || user.name || "Your Channel").trim() || "Your Channel";
  const creatorAvatar = user.avatar || "/platforms/streamview/streamview.svg";
  const creatorHandle = user.handle || "@creator";

  const creatorChannel =
    data?.channels?.find((channel) => channel.channelId === creatorChannelId) ||
    (creatorChannelId
      ? {
          channelId: creatorChannelId,
          name: creatorName,
          handle: creatorHandle,
          avatar: creatorAvatar,
          banner: "",
          description: "Welcome to your official channel.",
          subscriberCount: 0,
          videoCount: 0,
          joinedDate: new Date().toISOString().slice(0, 10),
          links: [],
          videos: [],
        }
      : null);

  const notifyNotImplemented = useCallback(feature=>setBoundary(feature), []);

  const creatorVideos = useMemo(() => {
    const allVideos = data?.videos || [];
    return allVideos.filter((video) => {
      if (!video) return false;
      if (video.origin === "studio") return video.channelId === creatorChannelId;
      if (!video.channelId) return true;
      return video.channelId === creatorChannelId;
    });
  }, [data, creatorChannelId]);

  const handleUpload = async ({ file, visibility, title, description, tags, onProgress } = {}) => {
    if (!file) return;
    try {
      setIsBusy(true);
      if (typeof onProgress === "function") {
        onProgress(null);
      }

      const nextTitle = (title || file.name || "Untitled").trim() || "Untitled upload";
      const nextDescription = (description || "").trim();
      const tagString = Array.isArray(tags) ? tags.join(",") : (tags || "");

      const nextVisibility = String(visibility || "public").toLowerCase();
      const uploadResponse = await uploadVideo(
        { file, title: nextTitle, description: nextDescription, tags: tagString, visibility: nextVisibility },
        { onProgress },
      );
      const uploadedVideos = uploadResponse?.state?.data?.videos || [];
      const newVideo = [...uploadedVideos].reverse().find((v) => v?.title === nextTitle);
      if (!newVideo) {
        throw new Error("Upload succeeded but video record not found.");
      }

      await api.finalizeVideo(newVideo.id);
      if (nextVisibility !== 'private') await api.publishVideo(newVideo.id);
      await refreshState();
      navigate("/studio/content");
      showToast(nextVisibility === "private" ? "Video uploaded as private draft" : "Video published");
    } catch (err) {
      console.error(err);
      showToast(err.message || "Upload failed.");
      throw err;
    } finally {
      setIsBusy(false);
    }
  };

  const handleSearch = useCallback(query=>navigate("/studio/content?q="+encodeURIComponent(query.trim())),[navigate]);

  useEffect(() => {
    if (consumeUploadIntent()) {
      setIsUploadModalOpen(true);
      navigate("/studio/content");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (state?.data?.open_upload_modal) {
      setIsUploadModalOpen(true);
    }
  }, [state]);

  return (
    <div className="min-h-screen bg-[#f9f9f9] text-[#0d0d0d] font-sans">
      <TopBar
        onCreateClick={() => setIsCreateMenuOpen(!isCreateMenuOpen)}
        onMenuClick={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
        channelName={creatorName}
        onNotImplemented={notifyNotImplemented}
        onSearch={handleSearch}
      />

      {isCreateMenuOpen && (
        <>
          <div
            className="fixed inset-0 z-40"
            onClick={() => setIsCreateMenuOpen(false)}
          />
          <div className="fixed top-14 right-20 bg-white border border-[#e5e5e5] rounded shadow-lg z-50 w-56 py-2">
            <button
              className="w-full text-left px-4 py-2 hover:bg-[#f2f2f2] flex items-center gap-3 text-[#0d0d0d]"
              onClick={() => {
                setIsCreateMenuOpen(false);
                setIsUploadModalOpen(true);
              }}
            >
              <svg viewBox="0 0 24 24" className="w-5 h-5 fill-current">
                <path d="M17 10.5V7c0-.55-.45-1-1-1H4c-.55 0-1 .45-1 1v10c0 .55.45 1 1 1h12c.55 0 1-.45 1-1v-3.5l4 4v-11l-4 4zM14 13h-3v3H9v-3H6v-2h3V8h2v3h3v2z"></path>
              </svg>
              <span className="text-sm">Upload videos</span>
            </button>
            <button
              className="w-full text-left px-4 py-2 hover:bg-[#f2f2f2] flex items-center gap-3 text-[#0d0d0d]"
              onClick={() => {
                setIsCreateMenuOpen(false);
                setIsGoLiveModalOpen(true);
              }}
            >
              <svg viewBox="0 0 24 24" className="w-5 h-5 fill-current">
                <path d="M17 10.5V7c0-.55-.45-1-1-1H4c-.55 0-1 .45-1 1v10c0 .55.45 1 1 1h12c.55 0 1-.45 1-1v-3.5l4 4v-11l-4 4z"></path>
              </svg>
              <span className="text-sm">Go live</span>
            </button>
            <button
              className="w-full text-left px-4 py-2 hover:bg-[#f2f2f2] flex items-center gap-3 text-[#0d0d0d]"
              onClick={() => {
                setIsCreateMenuOpen(false);
                setIsCreatePostModalOpen(true);
              }}
            >
              <svg viewBox="0 0 24 24" className="w-5 h-5 fill-current">
                <path d="M5 3c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2H5zm1 2h12v12H6V5zm9 7H9v2h6v-2z"></path>
              </svg>
              <span className="text-sm">Create post</span>
            </button>
            <div className="border-t border-[#e5e5e5] my-2"></div>
            <button
              className="w-full text-left px-4 py-2 hover:bg-[#f2f2f2] flex items-center gap-3 text-[#0d0d0d]"
              onClick={() => {
                setIsCreateMenuOpen(false);
                setIsPlaylistModalOpen(true);
              }}
            >
              <svg viewBox="0 0 24 24" className="w-5 h-5 fill-current">
                <path d="M22 7H2v1h20V7zm-9 5H2v-1h11v1zm0 4H2v-1h11v1zm2 3v-8l7 4-7 4z"></path>
              </svg>
              <span className="text-sm">New playlist</span>
            </button>
            <button
              className="w-full text-left px-4 py-2 hover:bg-[#f2f2f2] flex items-center gap-3 text-[#0d0d0d]"
              onClick={() => {
                setIsCreateMenuOpen(false);
                setIsPodcastModalOpen(true);
              }}
            >
              <svg viewBox="0 0 24 24" className="w-5 h-5 fill-current">
                <path d="M14 12c0 1.1-.9 2-2 2s-2-.9-2-2 .9-2 2-2 2 .9 2 2zm-2-9c-4.97 0-9 4.03-9 9s4.03 9 9 9 9-4.03 9-9-4.03-9-9-9zm0 16c-3.87 0-7-3.13-7-7s3.13-7 7-7 7 3.13 7 7-3.13 7-7 7z"></path>
              </svg>
              <span className="text-sm">New podcast</span>
            </button>
          </div>
        </>
      )}

      <Sidebar
        activeItem={activeView}
        onNavigate={(view) => {
          if (view === "settings") {
            setIsSettingsOpen(true);
          } else if (view === "send-feedback") {
            notifyNotImplemented("Send feedback");
          } else if (view === "dashboard") {
            navigate("/studio");
          } else if (view === "customization") {
            navigate("/studio/editing/profile");
          } else {
            navigate(`/studio/${view}`);
          }
        }}
        channelName={creatorName}
        isCollapsed={isSidebarCollapsed}
      />

      <div className={`pt-16 transition-all duration-300 ${isSidebarCollapsed ? 'pl-20' : 'pl-64'}`}>
        {activeView === "dashboard" && (
          <Dashboard
            videos={creatorVideos}
            commentsByVideo={data?.comments || {}}
            channel={creatorChannel}
            onUploadClick={() => setIsUploadModalOpen(true)}
            onGoLiveClick={() => setIsGoLiveModalOpen(true)}
            onCreatePostClick={() => setIsCreatePostModalOpen(true)}
            onSelectVideo={(videoId, tab = "details") => {
              if (!videoId) return;
              setSelectedVideoId(videoId);
              setSelectedVideoTab(tab);
              navigate("/studio/content");
            }}
            onNavigate={(view) => {
              if (view === "customization") {
                navigate("/studio/editing/profile");
              } else {
                navigate(`/studio/${view}`);
              }
            }}
            onNotImplemented={notifyNotImplemented}
          />
        )}
        {activeView === "content" && !selectedVideoId && (
          <Content
            videos={creatorVideos}
            commentsByVideo={data?.comments || {}}
            onVideoClick={(videoId, tab = "details") => {
              setSelectedVideoId(videoId);
              setSelectedVideoTab(tab);
            }}
            onUploadClick={() => setIsUploadModalOpen(true)}
            onNotImplemented={notifyNotImplemented}
          />
        )}
        {activeView === "content" && selectedVideoId && (
          <VideoEdit
            video={creatorVideos.find(
              (v) => getVideoId(v) === selectedVideoId || v?.id === selectedVideoId
            )}
            onBack={() => {
              setSelectedVideoId(null);
              setSelectedVideoTab("details");
            }}
            initialTab={selectedVideoTab}
            onNotImplemented={notifyNotImplemented}
          />
        )}
        {activeView === "subtitles" && (
          <Subtitles
            videos={creatorVideos.length > 0 ? creatorVideos : data?.videos || []}
            onVideoClick={(videoId) => {
              navigate("/studio/subtitles");
            }}
          />
        )}
        {activeView === "audio-library" && (
          <AudioLibrary onNotImplemented={notifyNotImplemented} />
        )}
        {activeView === "community" && (
          <Community
            videos={creatorVideos}
            onNotImplemented={notifyNotImplemented}
          />
        )}
        {activeView === "earn" && <Earn onNotImplemented={notifyNotImplemented} />}
        {activeView === "analytics" && (
          <Analytics
            videos={creatorVideos.length > 0 ? creatorVideos : data?.videos || []}
            commentsByVideo={data?.comments || {}}
            channel={creatorChannel}
            onSelectVideo={(videoId, tab = "analytics") => {
              if (!videoId) return;
              setSelectedVideoId(videoId);
              setSelectedVideoTab(tab);
              navigate("/studio/content");
            }}
            onNotImplemented={notifyNotImplemented}
          />
        )}
        {activeView === "customization" && (
          <Customization onNotImplemented={notifyNotImplemented} />
        )}
        {activeView !== "dashboard" &&
          activeView !== "content" &&
          activeView !== "subtitles" &&
          activeView !== "audio-library" &&
          activeView !== "community" &&
          activeView !== "earn" &&
          activeView !== "analytics" &&
          activeView !== "customization" && (
            <div className="p-8 text-center text-[#606060]">
              <h2 className="text-xl font-medium">Coming Soon</h2>
              <p>The {activeView} page is under construction.</p>
            </div>
          )}
      </div>

      {isUploadModalOpen && (
        <UploadModal
          onClose={() => setIsUploadModalOpen(false)}
          onUpload={handleUpload}
          onNotImplemented={notifyNotImplemented}
        />
      )}

      {isSettingsOpen && (
        <Settings
          isOpen={isSettingsOpen}
          onClose={() => setIsSettingsOpen(false)}
          onNotImplemented={notifyNotImplemented}
        />
      )}

      <PlaylistModal
        isOpen={isPlaylistModalOpen}
        onClose={() => setIsPlaylistModalOpen(false)}
        videoId={null}
      />

      <PodcastModal
        isOpen={isPodcastModalOpen}
        onClose={() => setIsPodcastModalOpen(false)}
        showToast={showToast}
      />

      {isGoLiveModalOpen && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50" onClick={() => setIsGoLiveModalOpen(false)}>
          <div
            className="bg-white rounded-lg w-full max-w-6xl max-h-[90vh] overflow-y-auto shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-6 py-4 border-b border-[#e5e5e5] flex items-center justify-between">
              <h2 className="text-xl font-medium text-[#0d0d0d]">Go live</h2>
              <button
                onClick={() => setIsGoLiveModalOpen(false)}
                className="p-2 hover:bg-[#f9f9f9] rounded-full transition-colors"
              >
                <svg viewBox="0 0 24 24" className="w-5 h-5 fill-[#606060]">
                  <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z" />
                </svg>
              </button>
            </div>
            <LiveStreaming onNotImplemented={notifyNotImplemented} />
          </div>
        </div>
      )}

      {boundary && <ServiceBoundary feature={boundary} onClose={()=>setBoundary(null)}/>}
      {isCreatePostModalOpen && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50" onClick={() => setIsCreatePostModalOpen(false)}>
          <div
            className="bg-white rounded-lg w-full max-w-2xl max-h-[90vh] overflow-y-auto shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-6 py-4 border-b border-[#e5e5e5] flex items-center justify-between">
              <h2 className="text-xl font-medium text-[#0d0d0d]">Create post</h2>
              <button
                onClick={() => setIsCreatePostModalOpen(false)}
                className="p-2 hover:bg-[#f9f9f9] rounded-full transition-colors"
              >
                <svg viewBox="0 0 24 24" className="w-5 h-5 fill-[#606060]">
                  <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z" />
                </svg>
              </button>
            </div>
            <CommunityPosts/>

          </div>
        </div>
      )}

      {(loading || isBusy) && (
        <div className="fixed bottom-4 right-4 bg-white border border-[#e5e5e5] text-sm text-[#606060] px-3 py-2 rounded shadow">
          Syncing studio data...
        </div>
      )}
    </div>
  );
}

export default function StudioApp() {
  // check if host starts with "studio."
  let path = "/studio";
  let isStudioHost = false;
  if (typeof window !== "undefined") {
    const hostname = window.location.hostname;
    isStudioHost = hostname.startsWith("studio.");
    if (isStudioHost) {
      path = "";
    }
  }

  return (
    <Router>
      <DataProvider>
        <Routes>
          {path && <Route path="/" element={<Navigate to="/studio" replace />} />}
          <Route path={path} element={<StudioShell />} />
          <Route path={`${path}/*`} element={<StudioShell />} />
          <Route path={`${path}/customization`} element={<Navigate to={`${path}/editing/profile`} replace />} />
        </Routes>
      </DataProvider>
    </Router>
  );
}
