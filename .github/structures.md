# Sign Connect — `src/` Workspace Structure

> **Project**: Sign Connect — Video Calling & Messaging for the Deaf community with real-time Vietnamese Sign Language (VSL) recognition.
>
> **Stack**: Next.js 16 (App Router) + React 19 + TypeScript + Tailwind CSS 4 + Prisma 7 (PostgreSQL) + Socket.IO 4 + Clerk Auth + Redux Toolkit + simple-peer (WebRTC)
>
> **Path alias**: `@/*` → `./src/*`

---

## 1. Entry Points

| File            | Purpose                                                                                                                                                                                 |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/server.ts` | Custom Node HTTP server — boots Next.js + Socket.IO on port 3000. Initialises global maps (`activeCallSessions`, `callCooldowns`, `usersInCall`) and wires the gateway WebSocket layer. |
| `src/proxy.ts`  | Clerk middleware — protects `/messages(.*)`, `/profile`, `/debug` routes via `clerkMiddleware` + `createRouteMatcher`. Exported as `config.matcher`.                                    |

---

## 2. Directory Map

```
src/
├── server.ts                          # Custom HTTP server (Next.js + Socket.IO)
├── proxy.ts                           # Clerk auth middleware
│
├── app/                               # ──── Next.js App Router ────
│   ├── layout.tsx                     # Root layout (ClerkProvider, StoreProvider, SocketProvider, GatewayListener, Toast)
│   ├── page.tsx                       # Landing page  (/)
│   ├── globals.css                    # Global styles (Tailwind)
│   ├── not-found.tsx                  # 404 page
│   │
│   ├── (clerk)/                       # Clerk auth route group
│   │   ├── sign-in/[[...sign-in]]/    # Sign-in page
│   │   └── sign-up/[[...sign-up]]/    # Sign-up page
│   │
│   ├── signing/
│   │   └── route.ts                   # Webhook/signing route
│   │
│   ├── messages/                      # Messages section
│   │   ├── layout.tsx                 # Messages layout
│   │   ├── layoutWrapper.tsx          # Layout wrapper — AreaPreferencesModal + PreloadRecognitionModal + MessagesHeader
│   │   ├── page.tsx                   # Conversations list (/messages)
│   │   └── [userId]/                  # Per-user chat
│   │       ├── layout.tsx
│   │       ├── page.tsx               # Chat page (/messages/:userId)
│   │       └── pageUserNotFound.tsx
│   │
│   ├── profile/                       # User profile section
│   │   ├── layout.tsx
│   │   ├── layoutWrapper.tsx
│   │   └── page.tsx                   # Profile page (/profile)
│   │
│   ├── debug/                         # Debug tools
│   │   ├── layout.tsx
│   │   └── page.tsx                   # Debug page (/debug)
│   │
│   └── api/                           # ──── Next.js API Routes ────
│       ├── deepgram/
│       │   └── token/route.ts         # GET    /api/deepgram/token     → Deepgram auth token for STT
│       │
│       ├── friends/
│       │   ├── route.ts               # GET    /api/friends           → list accepted friends
│       │   ├── request/route.ts       # POST   /api/friends/request   → send friend request
│       │   ├── requests/
│       │   │   ├── route.ts           # GET    /api/friends/requests  → pending incoming requests
│       │   │   └── sent/              #        /api/friends/requests/sent → sent requests
│       │   ├── accept/route.ts        # POST   /api/friends/accept
│       │   ├── reject/route.ts        # POST   /api/friends/reject
│       │   ├── cancel/route.ts        # POST   /api/friends/cancel
│       │   ├── remove/route.ts        # POST   /api/friends/remove
│       │   ├── blocks/
│       │   │   ├── route.ts           # POST   /api/friends/blocks    → block user
│       │   │   └── [userId]/          #        /api/friends/blocks/:userId → unblock
│       │   └── [userId]/
│       │       └── restriction/       # GET    /api/friends/:userId/restriction  → block status
│       │
│       ├── messages/
│       │   ├── route.ts               # GET    /api/messages           → list conversations
│       │   ├── find/route.ts          # GET    /api/messages/find      → search conversations
│       │   └── [userId]/
│       │       ├── route.ts           # GET/POST /api/messages/:userId → get/send messages
│       │       └── call/              #          /api/messages/:userId/call → initiate call
│       │
│       ├── user/
│       │   ├── sync/route.ts          # POST   /api/user/sync          → sync Clerk user to DB
│       │   └── area-preferences/route.ts # POST /api/user/area-preferences → set UserArea
│       │
│       └── users/
│           ├── search/route.ts        # GET    /api/users/search       → search users by name
│           └── [userId]/route.ts      # GET    /api/users/:userId      → get user profile
│
├── components/                        # ──── React Components ────
│   ├── auth/
│   │   └── AuthConditionalButton.tsx  # Auth-aware button (shows login/action)
│   │
│   ├── context/
│   │   ├── ClerkUserContext.tsx        # React context wrapping Clerk useUser() + custom bio/area metadata
│   │   ├── MediaDevicesContext.tsx     # Shared mic/camera device state (selection, permissions, preferences)
│   │   └── SocketContext.tsx           # Socket.IO provider + WebRTC peer management (video calling logic)
│   │
│   ├── layouts/
│   │   ├── CenteredLayout.tsx
│   │   ├── LinearPurpleBackground.tsx
│   │   └── MessagesBackground.tsx
│   │
│   ├── svg/                           # SVG icon components (21 icons)
│   │   ├── AcceptCallSVG.tsx, BackSVG.tsx, ChevronDownSVG.tsx, CommunitySVG.tsx,
│   │   ├── CrossSignSVG.tsx, DotsVerticalSVG.tsx, EndCallSVG.tsx, EyeSVG.tsx,
│   │   ├── InfoSVG.tsx, LogoutSVG.tsx, MessageSVG.tsx, MicrophoneOffSVG.tsx, MicrophoneSVG.tsx,
│   │   ├── RejectCallSVG.tsx, ResizeHandleSVG.tsx, SettingsSVG.tsx, SignLanguageSVG.tsx,
│   │   ├── SpinnerSVG.tsx, UserSVG.tsx, VideoCallSVG.tsx, VideoOffSVG.tsx
│   │
│   └── ui/
│       ├── atoms/                      # Primitive UI components
│       │   ├── Button.tsx
│       │   ├── ConfirmationModal.tsx
│       │   ├── Modal.tsx
│       │   ├── NoticeModal.tsx
│       │   └── SearchInput.tsx
│       │
│       ├── display/
│       │   ├── AvatarFrame.tsx
│       │   └── Toast.tsx               # react-toastify wrapper
│       │
│       ├── features/                   # Feature-level components
│       │   ├── GatewayListener.tsx      # Global WebSocket event dispatcher → Redux
│       │   ├── FindFriendsModal.tsx
│       │   ├── FriendRequestsModal.tsx
│       │   ├── MessageConversations.tsx # Conversation sidebar list
│       │   ├── MessagesHeader.tsx
│       │   ├── MessageUserInfo.tsx
│       │   ├── MessageBoxBackground.tsx
│       │   ├── MessageBoxChat.tsx       # Main chat container
│       │   ├── MessageBoxTitle.tsx
│       │   ├── MessageBoxRestrictionBanner.tsx
│       │   ├── AreaPreferencesModal.tsx  # Region dialect selector
│       │   ├── MessageBoxComponents/
│       │   │   ├── MessageBoxChatContent.tsx
│       │   │   └── MessageBoxChatCall.tsx
│       │   └── CallingComponents/
│       │       ├── CallingNotification.tsx  # Incoming call overlay
│       │       ├── CallingSettingsModal.tsx # Mic/cam settings before call
│       │       ├── MediaControls.tsx        # Mute/camera toggle during call
│       │       ├── StartCalling.tsx         # Outgoing call UI
│       │       ├── SubtitleOverlay.tsx      # Transcript subtitle overlay on video call
│       │       └── VideoCalling.tsx         # Active video call view
│       │
│       ├── feedback/
│       │   └── LoadingAnimation.tsx
│       │
│       └── informations/
│           ├── AreaPreferencesModal.tsx      # Region dialect selector
│           ├── CalibrationStep.tsx           # Body calibration WS step (pose landmarks → /ws/enrollment/calibrate)
│           ├── FineTuningStep.tsx            # Sign sample collection WS step (holistic landmarks → /ws/enrollment/finetune)
│           └── PreloadRecognitionModal.tsx   # Multi-step orchestrator: deaf-check → calibration → fine-tuning
│
├── hooks/                             # ──── Custom React Hooks ────
│   ├── useBreakpoint.tsx              # Responsive breakpoint detection
│   ├── useCallSound.ts               # Ringtone audio management
│   ├── useConversations.tsx           # Fetch & manage conversations (Redux)
│   ├── useDeepgramSTT.ts             # Deepgram live speech-to-text hook (WebSocket → P2P)
│   ├── useFetchUser.tsx               # Single user data loader
│   ├── useFriends.tsx                 # Friend list + requests (Redux)
│   ├── useGateway.ts                  # Listen to Socket.IO gateway events
│   ├── useHolisticCamera.ts           # MediaPipe holistic camera integration (for sign language)
│   ├── useMessages.tsx                # Per-conversation messages (Redux, cursor pagination)
│   ├── useVSLLandmarks.ts             # VSL AI server WebSocket hook (sign-language recognition)
│   └── useSmartSearch.ts              # Debounced search with caching
│
├── lib/                               # ──── Shared Libraries ────
│   ├── prisma.ts                      # Prisma client singleton
│   ├── callingConfig.ts               # WebRTC / calling configuration
│   │
│   ├── api/                           # Client-side API wrappers (fetch)
│   │   ├── index.ts                   # Re-exports all API functions
│   │   ├── friends.api.ts             # Friend request/accept/reject/cancel/remove/block/unblock
│   │   ├── messages.api.ts            # Conversations, messages, send, video-call accept/decline/cancel
│   │   └── users.api.ts              # getUser, searchUsers, syncUser
│   │
│   ├── constants/
│   │   ├── index.ts                   # Re-exports
│   │   ├── Contants.ts               # App constants: ONLINE_THRESHOLD, MAX_MESSAGE_LENGTH, CALL_RINGING_TIMEOUT_MS, CALL_COOLDOWN_MS, USER_AREA_INFO
│   │   ├── HTTPResponse.ts           # HTTP status codes + error message builders
│   │   └── Routes.ts                 # Route constants: ROUTES, PROTECTED_ROUTES, getDynamicRoute, HASH_ROUTES
│   │
│   └── utilities/
│       ├── index.ts                   # Re-exports
│       ├── APIResponseHandler.ts      # Standardized API response builder
│       ├── BackendUtils.tsx           # Server-side utility functions
│       ├── FrontendUtils.ts           # Client-side utility functions (fullNameParser, optimizeOpusSdp, etc.)
│       ├── socketClient.ts           # Socket.IO client singleton: initSocket(token), disconnectSocket(), sendGateway()
│       └── transcriptHandler.ts      # Transcript handler: converts DeepgramTranscript events into SubtitleEntry list
│
├── prisma/
│   └── schema.prisma                  # ──── Database Schema ────
│
├── redux/                             # ──── Redux Toolkit Store ────
│   ├── store.ts                       # configureStore (friends, conversations, messages, users)
│   ├── hooks.ts                       # Typed useAppDispatch / useAppSelector
│   ├── StoreProvider.tsx              # Redux Provider wrapper
│   │
│   ├── conversations/
│   │   └── ConversationsSlice.ts      # Conversation[] state + CRUD reducers
│   ├── friends/
│   │   └── FriendsSlice.ts            # requests/sent/friends/blocked/beBlocked maps + bulk ops
│   ├── messages/
│   │   └── MessagesSlice.ts           # Per-user normalized messages { ids[], entities{} } + cursor pagination
│   └── users/
│       └── UsersSlice.ts              # User cache { userId → UserData }
│
├── services/                          # ──── Backend Service Layer (Prisma) ────
│   ├── base.services.ts               # Abstract BaseService (holds Prisma client)
│   ├── user.service.ts                # CRUD: sync, search, area, lastSeen
│   ├── friendship.service.ts          # Friend request lifecycle + block/unblock
│   ├── message.service.ts             # Create/fetch messages, cursor pagination
│   ├── conversation.service.ts        # Upsert conversations, fetch with last message
│   └── callLog.service.ts             # Initiate/end calls, update status
│
├── types/
│   └── index.d.ts                     # Global type augmentations (global.io, global.activeCallSessions, etc.) + BEResponse<T>, PeerData
│
└── websocket/                         # ──── WebSocket Gateway (Server-side Socket.IO) ────
    ├── baseIOServer.ts                # Base class wrapping Socket.IO Server
    ├── baseSocket.ts                  # Base class wrapping a single Socket
    ├── middleware.ts                   # Clerk JWT verification for Socket.IO connections
    ├── protocol.ts                    # Discord-inspired gateway protocol: opcodes, events, typed payloads
    │
    ├── gateway/                       # Dispatch helpers (server → client event emitters)
    │   ├── index.ts                   # Re-exports all gateway dispatchers
    │   ├── call.ts                    # Call event dispatchers
    │   ├── friendship.ts              # Friendship event dispatchers
    │   ├── messages.ts                # Message event dispatchers
    │   └── utils.ts                   # buildDispatch(), emitToSocket() helpers
    │
    ├── handler/
    │   └── CallAction.ts              # Handles op 31 CALL_ACTION: CALL_END, CALL_RECEIVE_OFFER/ANSWER/ICE
    │
    ├── manager/
    │   └── CallManager.ts             # Per-call session state machine: ring timeout, answer, end, cleanup
    │
    └── utilities/
        └── RetrieveCurrent.ts         # On reconnect: re-rings if user has a pending incoming call
```

---

## 3. Database Schema (Prisma)

**Models**: `User`, `Friendship`, `Message`, `CallLog`, `Conversation`

**Enums**: `UserArea` (`Nam`, `Trung`, `Bac`), `FriendshipStatus` (`PENDING`, `ACCEPTED`, `REJECTED`, `BLOCKED`, `BE_BLOCKED`), `MessageType` (`TEXT`, `IMAGE`, `VIDEO`, `CALL`, `SYSTEM`), `CallStatus` (`CANCELLED`, `MISSED`, `ANSWERED`, `DECLINED`, `COMPLETED`, `FAILED`)

| Model          | Key Fields                                                                                              | Relations                                                                                     |
| -------------- | ------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| `User`         | `userId` (unique), `email?`, `firstName`, `lastName`, `avatar?`, `bio?`, `area?` (UserArea), `lastSeen` | → Friendship (sent/received), Message (sent/received), CallLog, Conversation (as user1/user2) |
| `Friendship`   | `id` (uuid), `status`, `senderId`, `receiverId`                                                         | → User (sender/receiver)                                                                      |
| `Message`      | `id` (uuid), `content?`, `type`, `isRead`, `senderId`, `receiverId`, `callLogId?`                       | → User (sender/receiver), CallLog?, Conversation (lastMessage backref)                        |
| `CallLog`      | `id` (uuid), `status`, `startedAt`, `endedAt?`, `callerId`, `receiverId`                                | → User (caller), Message                                                                      |
| `Conversation` | `user1Id` + `user2Id` (unique pair), `lastMessageId?`                                                   | → User (user1/user2), Message (lastMessage)                                                   |

---

## 4. WebSocket Gateway Protocol

Discord-inspired event system over Socket.IO:

| Opcode | Name            | Direction       | Purpose                                             |
| ------ | --------------- | --------------- | --------------------------------------------------- |
| 0      | `DISPATCH`      | Server → Client | Real event with `t` (event name) and `d` (data)     |
| 1      | `HEARTBEAT`     | Client → Server | Keep-alive ping                                     |
| 10     | `HELLO`         | Server → Client | Sent after connection, contains `heartbeatInterval` |
| 11     | `HEARTBEAT_ACK` | Server → Client | Response to `HEARTBEAT`                             |
| 31     | `CALL_ACTION`   | Client → Server | Call control actions (end, offer, answer, ICE)      |

**Dispatch Events (t)**:

- **Messages**: `MESSAGE_CREATE`
- **Friendship**: `FRIEND_REQUEST_CREATE`, `FRIEND_REQUEST_ACCEPT`, `FRIEND_REQUEST_REJECT`, `FRIEND_REQUEST_CANCEL`, `FRIEND_REMOVE`, `FRIEND_BLOCK`, `FRIEND_UNBLOCK`
- **Calling**: `CALL_INCOMING`, `CALL_ACCEPTED`, `CALL_REJECTED`, `CALL_ENDED`, `CALL_OFFER`, `CALL_ANSWER`, `CALL_ICE_CANDIDATE`
- **Call Actions (Client → Server)**: `CALL_END`, `CALL_RECEIVE_OFFER`, `CALL_RECEIVE_ANSWER`, `CALL_RECEIVE_ICE_CANDIDATE`

---

## 5. Redux Store Shape

```
RootState
├── friends: { requests, sent, friends, blocked, beBlocked, isLoading, isInitialized }
│   (all maps: Record<userId, requestId|true>)
├── conversations: { conversations: Conversation[], isLoading, hasMore, nextCursor, isInitialized }
├── messages: Record<userId, { ids[], entities: Record<msgId, Message>, isLoading, hasMore, cursor }>
└── users: { value: Record<userId, UserData> }
```

---

## 6. Key Types

```typescript
// src/types/index.d.ts
interface BEResponse<T> { message: string; code: number; success: boolean; data: T }
interface PeerData { peerConnection: Peer.Instance; stream: MediaStream | undefined }

// Global augmentations
global.io: SocketIOServer
global.activeCallSessions: Map<string, CallManager>    // callLogId → CallManager
global.callCooldowns: Map<string, number>               // `${callerId}:${receiverId}` → expiry timestamp
global.usersInCall: Map<string, string>                 // userId → callLogId

// Redux types
type UserData = { userId, firstName, lastName, avatar, bio }
type Message = { id, content, type: MessageType, createdAt, sentByUser, metadata }
type Conversation = { userId, lastMessage, updatedAt }
type FriendsState = { requests, sent, friends, blocked, beBlocked: Record<string, string|true> }
```

---

## 7. Authentication Flow

1. **Clerk** handles sign-in/sign-up (`(clerk)/sign-in`, `(clerk)/sign-up`)
2. **Clerk middleware** (`proxy.ts`) protects routes: `/messages(.*)`, `/profile`, `/debug`
3. **API routes** use `auth()` from `@clerk/nextjs/server` to get the current user ID
4. **Socket.IO** connections send Clerk session token in `auth.token`; server middleware (`websocket/middleware.ts`) verifies via `verifyToken()` and sets `socket.data.userId`
5. **User sync**: POST `/api/user/sync` upserts Clerk user data into the Prisma `User` table

---

## 8. Video Calling Flow (WebRTC via simple-peer)

1. Caller hits POST `/api/messages/:userId/call` → creates `CallLog` + `Message` in DB
2. Server creates `CallManager` → dispatches `CALL_INCOMING` to receiver via gateway
3. Receiver accepts → API notifies server → server dispatches `CALL_ACCEPTED`
4. Peers exchange SDP offer/answer + ICE candidates via op 31 `CALL_ACTION` through the server
5. `simple-peer` establishes direct P2P media connection
6. Either party can end → `CALL_END` action → `CallManager.endCall()` → dispatches `CALL_ENDED`
7. `SocketContext.tsx` manages the full peer lifecycle on the client side
