import next from 'next';
import { createServer } from 'node:http';
import { Server } from 'socket.io';
import { authenticateSocket } from './websocket/middleware';
import {
	dispatchCallAccepted,
	dispatchCallAnswer,
	dispatchCallEnded,
	dispatchCallIceCandidate,
	dispatchCallIncoming,
	dispatchCallOffer,
	dispatchCallRejected,
} from './websocket/gateway';
import {
	ClientPayload,
	GatewayEvent,
	GatewayOpcode,
	HeartbeatAckPayload,
	HelloPayload,
} from './websocket/protocol';

const dev = process.env.NODE_ENV !== 'production';

console.log(
	`> Running in ${dev ? 'development' : 'production'} mode, starting server...`
);

const hostname = 'localhost';
const port = 3000;

/** How often clients should send a heartbeat (ms). */
const HEARTBEAT_INTERVAL = 41_250;

// ── Server-side call session & cooldown caches ──────────────────────────────
// Maps callLogId → { callerId, receiverId, callerInfo } — only active calls
export const activeCallSessions = new Map<
	string,
	{
		callerId: string;
		receiverId: string;
		callerInfo: {
			userId: string;
			firstName: string;
			lastName: string;
			avatar: string | null;
		};
	}
>();

// Maps `${callerId}:${receiverId}` → expiry timestamp
export const callCooldowns = new Map<string, number>();

// Maps userId → callLogId — tracks users currently in a call / ringing
export const usersInCall = new Map<string, string>();

// Maps callLogId → timeout handle — auto-miss timers
export const callRingingTimers = new Map<
	string,
	ReturnType<typeof setTimeout>
>();

// when using middleware `hostname` and `port` must be provided below
const app = next({ dev, hostname, port });
const handler = app.getRequestHandler();

// ── Helper: clean up a call session and all associated state ────────────────
async function cleanupCallSession(
	callLogId: string,
	status: 'MISSED' | 'CANCELLED' | 'DECLINED' | 'COMPLETED'
) {
	const session = activeCallSessions.get(callLogId);
	if (!session) return null;

	// Clear ringing timer if still active
	const timer = callRingingTimers.get(callLogId);
	if (timer) {
		clearTimeout(timer);
		callRingingTimers.delete(callLogId);
	}

	activeCallSessions.delete(callLogId);
	usersInCall.delete(session.callerId);
	usersInCall.delete(session.receiverId);

	// Persist status to DB (lazy import — prisma requires .env to be loaded)
	const { callService } = await import('./services/call.service');
	if (status === 'COMPLETED') {
		await callService.endCall(callLogId, status as never);
	} else {
		await callService.updateCallStatus(callLogId, status as never);
	}

	return session;
}

app.prepare().then(() => {
	const httpServer = createServer(handler);

	const io = new Server(httpServer, {
		cors: {
			origin: `http://${hostname}:${port}`,
			methods: ['GET', 'POST'],
		},
	});

	// Make io accessible to API routes via global.io
	global.io = io;

	// Make call caches accessible to API routes
	global.activeCallSessions = activeCallSessions;
	global.callCooldowns = callCooldowns;
	global.usersInCall = usersInCall;
	global.callRingingTimers = callRingingTimers;

	// Verify Clerk JWT on every incoming connection.
	// Sets socket.data.userId on success; rejects with an error otherwise.
	io.use(authenticateSocket);

	io.on('connection', (socket) => {
		const userId = socket.data.userId as string;
		console.log(`[Gateway] User ${userId} connected (socket ${socket.id})`);

		// ── Personal room ────────────────────────────────────────────────────
		socket.join(userId);

		// ── HELLO ────────────────────────────────────────────────────────────
		const helloPayload: HelloPayload = {
			op: GatewayOpcode.HELLO,
			t: null,
			d: { heartbeatInterval: HEARTBEAT_INTERVAL },
		};
		socket.emit('gateway', helloPayload);

		// ── Re-send CALL_INCOMING if this user has an active ringing call ────
		const existingCallLogId = usersInCall.get(userId);
		if (existingCallLogId) {
			const session = activeCallSessions.get(existingCallLogId);
			if (session && session.receiverId === userId) {
				// Re-dispatch CALL_INCOMING so new tabs/reconnects see the ring
				dispatchCallIncoming(userId, {
					callLogId: existingCallLogId,
					caller: session.callerInfo,
				});
			}
		}

		// ── Client → Server events ───────────────────────────────────────────

		socket.on('gateway', async (payload: ClientPayload) => {
			if (payload.op === GatewayOpcode.HEARTBEAT) {
				const ackPayload: HeartbeatAckPayload = {
					op: GatewayOpcode.HEARTBEAT_ACK,
					t: null,
					d: null,
				};
				socket.emit('gateway', ackPayload);
				return;
			}

			if (payload.op !== GatewayOpcode.DISPATCH) return;

			// ── WebRTC signaling relay ──────────────────────────────────
			if (
				payload.t === GatewayEvent.CALL_OFFER ||
				payload.t === GatewayEvent.CALL_ANSWER ||
				payload.t === GatewayEvent.CALL_ICE_CANDIDATE
			) {
				const session = payload.d?.callLogId
					? activeCallSessions.get(payload.d.callLogId)
					: null;
				if (!session) return;

				const isParticipant =
					session.callerId === userId || session.receiverId === userId;
				if (!isParticipant) return;

				const targetUserId =
					session.callerId === userId ? session.receiverId : session.callerId;

				if (payload.t === GatewayEvent.CALL_OFFER) {
					dispatchCallOffer(targetUserId, payload.d);
				} else if (payload.t === GatewayEvent.CALL_ANSWER) {
					dispatchCallAnswer(targetUserId, payload.d);
				} else if (payload.t === GatewayEvent.CALL_ICE_CANDIDATE) {
					dispatchCallIceCandidate(targetUserId, payload.d);
				}
				return;
			}

			// ── CALL_ACCEPT ─────────────────────────────────────────────
			if (payload.t === GatewayEvent.CALL_ACCEPT) {
				const { callLogId } = payload.d;
				const session = activeCallSessions.get(callLogId);
				if (!session || session.receiverId !== userId) return;

				// Clear the ringing timer
				const timer = callRingingTimers.get(callLogId);
				if (timer) {
					clearTimeout(timer);
					callRingingTimers.delete(callLogId);
				}

				const { callService: cs } = await import('./services/call.service');
				await cs.updateCallStatus(callLogId, 'ANSWERED' as never);

				dispatchCallAccepted(session.callerId, {
					callLogId,
					userId,
				});
				return;
			}

			// ── CALL_REJECT (decline / cancel) ─────────────────────────
			if (payload.t === GatewayEvent.CALL_REJECT) {
				const { callLogId } = payload.d;
				const session = activeCallSessions.get(callLogId);
				if (!session) return;

				const isReceiver = session.receiverId === userId;
				const isCaller = session.callerId === userId;
				if (!isReceiver && !isCaller) return;

				const reason = isCaller ? 'cancelled' : 'declined';
				const status = isCaller ? 'CANCELLED' : 'DECLINED';
				const targetUserId = isCaller ? session.receiverId : session.callerId;

				await cleanupCallSession(callLogId, status as never);

				dispatchCallRejected(targetUserId, {
					callLogId,
					userId,
					reason,
				});
				return;
			}

			// ── CALL_END (hang up active call) ─────────────────────────
			if (payload.t === GatewayEvent.CALL_END) {
				const { callLogId } = payload.d;
				const session = activeCallSessions.get(callLogId);
				if (!session) return;

				const isParticipant =
					session.callerId === userId || session.receiverId === userId;
				if (!isParticipant) return;

				const targetUserId =
					session.callerId === userId ? session.receiverId : session.callerId;

				const { callService: csEnd } = await import('./services/call.service');
				const callLog = await csEnd.endCall(callLogId, 'COMPLETED' as never);

				// Clean up without double-persisting
				const timer = callRingingTimers.get(callLogId);
				if (timer) {
					clearTimeout(timer);
					callRingingTimers.delete(callLogId);
				}
				activeCallSessions.delete(callLogId);
				usersInCall.delete(session.callerId);
				usersInCall.delete(session.receiverId);

				dispatchCallEnded(targetUserId, {
					callLogId,
					userId,
					duration: callLog.duration,
				});
				return;
			}

			// ── CALL_COOLDOWN (reject + set cooldown) ───────────────────
			if (payload.t === GatewayEvent.CALL_COOLDOWN) {
				const { callLogId } = payload.d;
				const session = activeCallSessions.get(callLogId);
				if (!session || session.receiverId !== userId) return;

				await cleanupCallSession(callLogId, 'DECLINED' as never);

				// Set cooldown
				const { default: Consts } = await import('./lib/constants/Contants');
				const cooldownKey = `${session.callerId}:${userId}`;
				const cooldownMs = Consts.CALL_COOLDOWN_MS;
				callCooldowns.set(cooldownKey, Date.now() + cooldownMs);
				setTimeout(() => {
					callCooldowns.delete(cooldownKey);
				}, cooldownMs);

				dispatchCallRejected(session.callerId, {
					callLogId,
					userId,
					reason: 'cooldown',
				});
				return;
			}
		});

		// Join a private conversation room so real-time messages can be
		// targeted to only the two participants.
		// Room name is always the two userIds sorted and joined with '-'.
		socket.on('join-conversation', ({ friendId }: { friendId: string }) => {
			const roomId = [userId, friendId].sort().join('-');
			socket.join(roomId);
			console.log(
				`[Gateway] User ${userId} joined conversation room: ${roomId}`
			);
		});

		socket.on('leave-conversation', ({ friendId }: { friendId: string }) => {
			const roomId = [userId, friendId].sort().join('-');
			socket.leave(roomId);
			console.log(`[Gateway] User ${userId} left conversation room: ${roomId}`);
		});

		// ── Disconnect ───────────────────────────────────────────────────────
		socket.on('disconnect', () => {
			console.log(`[Gateway] User ${userId} disconnected`);
		});
	});

	httpServer
		.once('error', (err) => {
			console.error(err);
			process.exit(1);
		})
		.listen(port, () => {
			console.log(`> Ready on http://${hostname}:${port}`);
			console.log(`> Gateway (Socket.IO) running`);
		});
});
