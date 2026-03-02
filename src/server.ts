import next from 'next';
import { createServer } from 'node:http';
import { Server } from 'socket.io';
import { authenticateSocket } from './websocket/middleware';
import {
	ClientPayload,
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

// when using middleware `hostname` and `port` must be provided below
const app = next({ dev, hostname, port });
const handler = app.getRequestHandler();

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

	io.on('connection', (socket) => {
		const userId = socket.data.userId as string;
		console.log(`[Gateway] User ${userId} connected (socket ${socket.id})`);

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

		socket.on('gateway', (payload: ClientPayload) => {
			if (payload.op === GatewayOpcode.HEARTBEAT) {
				const ackPayload: HeartbeatAckPayload = {
					op: GatewayOpcode.HEARTBEAT_ACK,
					t: null,
					d: null,
				};
				socket.emit('gateway', ackPayload);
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
