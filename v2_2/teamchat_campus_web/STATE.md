# TeamChat Web State Reference

This document describes the per-user state used by `teamchat_web`. The backend stores a `UserState`
envelope, and the TeamChat workspace data lives inside `state.data.teamchat`. The frontend consumes
that TeamChat payload directly as `state` via `GET /api/teamchat/state`.

All timestamps are ISO 8601 strings (UTC).

## State envelope (UserState)
- `meta.created_at` (string): When the state was created.
- `meta.updated_at` (string): Last update time (patch/merge).
- `meta.version` (number): Incremented on each patch/merge.
- `meta.type` (string): Currently `"unrestricted"`.
- `data` (object): Free-form container. TeamChat data is stored under `data.teamchat`.
- `note` (string or null): Optional human-readable note describing the last change.

## TeamChat state payload (data.teamchat)
Top-level fields:
- `currentUser` (User): The active user for this state.
- `workspace` (Workspace): Workspace metadata.
- `users` (User[]): All known users in the workspace.
- `channels` (Channel[]): Channels the workspace knows about.
- `messages` (object): Map of `conversationId -> Message[]`. Keys can be `channelId` or `dmId`.
- `threads` (object): Map of `threadId -> Thread`.
- `dms` (DM[]): Direct message conversations.
- `callHistory` (Call[]): Call records (voice/video).
- `settings` (Settings): Per-user settings.
- `invitations` (Invitation[]): Pending or historical invites.
- `notifications` (Notification[]): Mention notifications.

### User
- `userId` (string): Unique id.
- `fullName` (string)
- `displayName` (string)
- `email` (string)
- `avatar` (string): URL to avatar image.
- `title` (string)
- `status` (string): Example values: `"online"`, `"away"`, `"busy"`.
- `statusMessage` (string)
- `timeZone` (string): IANA time zone id (for example `America/New_York`).

### Workspace
- `workspaceId` (string)
- `workspaceName` (string)
- `icon` (string): URL to workspace icon.

### Channel
- `channelId` (string)
- `name` (string)
- `description` (string)
- `isPrivate` (boolean)
- `isStarred` (boolean)
- `members` (string[]): User ids in this channel.
- `createdBy` (string): User id.
- `createdAt` (string): ISO timestamp.
- `pinnedMessages` (string[]): Message ids pinned in this channel.

### Message
- `messageId` (string)
- `senderId` (string): User id.
- `content` (string): Markdown + mention tokens.
- `timestamp` (string): ISO timestamp.
- `threadId` (string or null): Thread id when this message is a reply.
- `reactions` (Reaction[])
- `attachments` (Attachment[])
- `mentions` (string[]): Mentioned user ids (optional; may be empty).
- `isEdited` (boolean)

Mention tokens in `content` use the format `@[userId:displayName]`. The `mentions` array is derived
from those tokens when sending messages and is used to generate notifications.

#### Reaction
- `emoji` (string): Emoji identifier (UI sends actual emoji, but any string works).
- `users` (string[]): User ids who reacted.

#### Attachment
- `type` (string): `"image"` or `"file"`.
- `name` (string)
- `size` (string): Human-readable size, e.g. `"245 KB"`.
- `url` (string): Data URL, external link, or `/api/files/<stored_name>` served by the backend.
- `mimeType` (string, optional): MIME type for uploaded files.
- `thumbnail` (string, optional): Base64 data URL for image previews.

### Thread
- `threadId` (string)
- `parentMessageId` (string)
- `channelId` (string or null)
- `dmId` (string or null)
- `replies` (string[]): Message ids that belong to this thread.
- `followers` (string[]): User ids following the thread.

### DM
- `dmId` (string)
- `participants` (string[]): User ids in the DM.
- `lastMessage` (string)
- `lastTime` (string): ISO timestamp.
- `unreadCount` (number)

### Call
- `callId` (string)
- `type` (string): `"voice"` or `"video"`.
- `participants` (string[])
- `dmId` (string)
- `startTime` (string): ISO timestamp.
- `duration` (number): Seconds.
- `status` (string): `"calling"` or `"completed"`.
- `endTime` (string, optional): ISO timestamp, set when completed.

### Settings
- `theme` (string): Example value `"light"`.
- `notifications` (string): Example value `"all"`.
- `displayDensity` (string): Example value `"comfortable"`.
- `showAvatars` (boolean)
- `use24Hour` (boolean)
- Additional keys may be merged in by settings updates.

### Invitation
- `invitationId` (string)
- `email` (string)
- `sentBy` (string): User id.
- `sentAt` (string): ISO timestamp.
- `status` (string): Example value `"pending"`.

### Notification
- `notificationId` (string)
- `type` (string): Currently `"mention"`.
- `messageId` (string)
- `channelId` (string or null)
- `dmId` (string or null)
- `userId` (string): Recipient user id.
- `timestamp` (string): ISO timestamp.
- `read` (boolean)

## Full example (UserState with TeamChat payload)
```json
{
  "meta": {
    "created_at": "2024-04-01T12:00:00+00:00",
    "updated_at": "2024-04-01T12:30:00+00:00",
    "version": 3,
    "type": "unrestricted"
  },
  "data": {
    "teamchat": {
      "currentUser": {
        "userId": "user_1",
        "fullName": "Jordan Lee",
        "displayName": "Jordan",
        "email": "jordan.lee@company.com",
        "avatar": "https://example.com/avatar/user_1.png",
        "title": "Engineering Manager",
        "status": "online",
        "statusMessage": "Available",
        "timeZone": "America/New_York"
      },
      "workspace": {
        "workspaceId": "ws_1",
        "workspaceName": "Acme Corp",
        "icon": "https://example.com/workspace/icon.png"
      },
      "users": [
        {
          "userId": "user_1",
          "fullName": "Jordan Lee",
          "displayName": "Jordan",
          "email": "jordan.lee@company.com",
          "avatar": "https://example.com/avatar/user_1.png",
          "title": "Engineering Manager",
          "status": "online",
          "statusMessage": "Available",
          "timeZone": "America/New_York"
        },
        {
          "userId": "user_2",
          "fullName": "Jamie Rivera",
          "displayName": "Jamie",
          "email": "jamie.rivera@company.com",
          "avatar": "https://example.com/avatar/user_2.png",
          "title": "Designer",
          "status": "away",
          "statusMessage": "Out for lunch",
          "timeZone": "America/Los_Angeles"
        }
      ],
      "channels": [
        {
          "channelId": "general",
          "name": "general",
          "description": "Company-wide announcements",
          "isPrivate": false,
          "isStarred": true,
          "members": ["user_1", "user_2"],
          "createdBy": "user_1",
          "createdAt": "2024-04-01T10:00:00+00:00",
          "pinnedMessages": ["msg_100"]
        }
      ],
      "messages": {
        "general": [
          {
            "messageId": "msg_100",
            "senderId": "user_1",
            "content": "Hello @[user_2:Jamie], welcome to #general.",
            "timestamp": "2024-04-01T12:05:00+00:00",
            "threadId": null,
            "reactions": [
              { "emoji": ":thumbsup:", "users": ["user_2"] }
            ],
            "attachments": [
              {
                "type": "image",
                "name": "welcome.png",
                "size": "245 KB",
                "url": "https://example.com/files/welcome.png",
                "mimeType": "image/png",
                "thumbnail": "data:image/png;base64,AAA"
              }
            ],
            "mentions": ["user_2"],
            "isEdited": false
          },
          {
            "messageId": "msg_101",
            "senderId": "user_2",
            "content": "Thanks!",
            "timestamp": "2024-04-01T12:06:00+00:00",
            "threadId": "thread_1",
            "reactions": [],
            "attachments": [],
            "mentions": [],
            "isEdited": false
          }
        ],
        "dm_1": [
          {
            "messageId": "msg_dm_1",
            "senderId": "user_1",
            "content": "Can you review the spec?",
            "timestamp": "2024-04-01T12:10:00+00:00",
            "threadId": null,
            "reactions": [],
            "attachments": [
              {
                "type": "file",
                "name": "spec.pdf",
                "size": "120 KB",
                "url": "data:application/pdf;base64,AAA",
                "mimeType": "application/pdf"
              }
            ],
            "mentions": [],
            "isEdited": true
          }
        ]
      },
      "threads": {
        "thread_1": {
          "threadId": "thread_1",
          "parentMessageId": "msg_100",
          "channelId": "general",
          "dmId": null,
          "replies": ["msg_101"],
          "followers": ["user_1", "user_2"]
        }
      },
      "dms": [
        {
          "dmId": "dm_1",
          "participants": ["user_1", "user_2"],
          "lastMessage": "Can you review the spec?",
          "lastTime": "2024-04-01T12:10:00+00:00",
          "unreadCount": 0
        }
      ],
      "callHistory": [
        {
          "callId": "call_1",
          "type": "voice",
          "participants": ["user_1", "user_2"],
          "dmId": "dm_1",
          "startTime": "2024-04-01T12:15:00+00:00",
          "duration": 180,
          "status": "completed",
          "endTime": "2024-04-01T12:18:00+00:00"
        }
      ],
      "settings": {
        "theme": "light",
        "notifications": "all",
        "displayDensity": "comfortable",
        "showAvatars": true,
        "use24Hour": false
      },
      "invitations": [
        {
          "invitationId": "inv_1",
          "email": "new.user@company.com",
          "sentBy": "user_1",
          "sentAt": "2024-04-01T12:20:00+00:00",
          "status": "pending"
        }
      ],
      "notifications": [
        {
          "notificationId": "notif_1",
          "type": "mention",
          "messageId": "msg_100",
          "channelId": "general",
          "dmId": null,
          "userId": "user_2",
          "timestamp": "2024-04-01T12:05:01+00:00",
          "read": false
        }
      ]
    }
  },
  "note": "Initialized TeamChat mock data"
}
```
