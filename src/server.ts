import next from 'next';
import { createServer } from 'node:http';
import { Server } from 'socket.io';
import { CallActionSocket } from './websocket/handler/CallAction';
import { authenticateSocket } from './websocket/middleware';
import {
	ClientToServerPayload,
	GatewayOpcode,
	HeartbeatAckPayload,
	HelloPayload,
} from './websocket/protocol';
import RetrieveCurrent from './websocket/utilities/RetrieveCurrent';

const dev = process.env.NODE_ENV !== 'production';

console.log(
	`> Running in ${dev ? 'development' : 'production'} mode, starting server...`
);

const hostname = 'localhost';
const port = 3000;

/** How often clients should send a heartbeat (ms). */
const HEARTBEAT_INTERVAL = 41_250;

// when using middleware `hostname` and `port` must be provided below
const app = next({ dev, hostname, port });
const handler = app.getRequestHandler();

// Initialize global maps for call management
global.activeCallSessions = new Map();
global.callCooldowns = new Map();
global.usersInCall = new Map();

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

	// Verify Clerk JWT on every incoming connection.
	// Sets socket.data.userId on success; rejects with an error otherwise.
	io.use(authenticateSocket);

	io.on('connection', async (socket) => {
		const userId = socket.data.userId as string;
		console.log(`[Gateway] User ${userId} connected (socket ${socket.id})`);

		// Handler
		const callActionSocket = new CallActionSocket(io, socket);

		// ── Personal room ────────────────────────────────────────────────────
		// Each user joins a room named after their userId so API routes can
		// reach them with  io.to(userId).emit(...)  without a lookup map.
		socket.join(userId);

		// ── HELLO ────────────────────────────────────────────────────────────
		// Mirroring Discord: server sends HELLO immediately after connection
		// so the client knows the expected heartbeat cadence.
		const helloPayload: HelloPayload = {
			op: GatewayOpcode.HELLO,
			t: null,
			d: { heartbeatInterval: HEARTBEAT_INTERVAL },
		};
		socket.emit('gateway', helloPayload);

		// ── Client → Server events ───────────────────────────────────────────

		socket.on('gateway', async (payload: ClientToServerPayload) => {
			switch (payload.op) {
				case GatewayOpcode.HEARTBEAT:
					const ackPayload: HeartbeatAckPayload = {
						op: GatewayOpcode.HEARTBEAT_ACK,
						t: null,
						d: null,
					};
					socket.emit('gateway', ackPayload);
					break;
				case GatewayOpcode.CALL_ACTION:
					await callActionSocket.handle(payload);
					break;
				default:
					console.warn(
						`Unknown opcode ${(payload as ClientToServerPayload).op} from user ${userId}`
					);
					break;
			}
		});

		// ── Disconnect ───────────────────────────────────────────────────────
		socket.on('disconnect', async () => {
			console.log(`[Gateway] User ${userId} disconnected`);

			await callActionSocket.handleOnDisconnect();
		});

		// ── Retrieve current state ─────────────────────────────────────────────
		RetrieveCurrent(socket);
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
