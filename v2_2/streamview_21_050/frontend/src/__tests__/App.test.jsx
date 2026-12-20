import { render, screen, waitFor } from '@testing-library/react';
import App from '../App';

const buildResponse = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

describe('App', () => {
  const statePayload = {
    user_id: 'test-user',
    data: {
        user: {
          userId: 'user-1',
          displayName: 'Test User',
          email: 'test@example.com',
          handle: '@test',
          avatar: '/streamview.svg',
          subscribedChannels: [],
          watchHistory: [],
          likedVideos: [],
          watchLater: [],
          playlists: [],
        },
        videos: [
          {
            videoId: 'video-1',
            title: 'Test Video',
            description: 'Test description',
            channelId: 'channel-1',
            channelName: 'Channel One',
            channelAvatar: '/streamview.svg',
            thumbnail: '/streamview.svg',
            duration: '1:00',
            uploadDate: '2024-01-01T00:00:00Z',
            viewCount: 10,
            likeCount: 1,
            category: 'Tech',
            videoUrl: 'https://www.youtube.com/embed/M7lc1UVf-VE?rel=0',
            watchUrl: 'https://www.youtube.com/watch?v=M7lc1UVf-VE',
          },
        ],
        channels: [
          {
            channelId: 'channel-1',
            name: 'Channel One',
            handle: '@channelone',
            avatar: '/streamview.svg',
            banner: '/streamview.svg',
            description: 'Channel description',
            subscriberCount: 10,
            videoCount: 1,
            joinedDate: '2020-01-01',
            links: [],
            videos: [],
          },
        ],
        comments: {},
        playlists: [],
        notifications: [],
        categories: ['All', 'Tech'],
    },
  };

  beforeEach(() => {
    global.fetch = vi.fn(async () => buildResponse(statePayload));
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders the StreamView header and home feed', async () => {
    render(<App />);

    expect(await screen.findByText(/StreamView/i)).toBeInTheDocument();
    expect(await screen.findByText(/Test Video/i)).toBeInTheDocument();
    await waitFor(() => expect(global.fetch).toHaveBeenCalledTimes(1));
  });
});
