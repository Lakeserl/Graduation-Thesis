import next from 'next';
import { createServer } from 'node:http';
import { Server } from 'socket.io';
import { authenticateSocket } from './websocket/middleware';

const dev = process.env.NODE_ENV !== 'production';

console.log(
	`> Running in ${dev ? 'development' : 'production'} mode, starting server...`
);

const hostname = 'localhost';
const port = 3000;
// when using middleware `hostname` and `port` must be provided below
const app = next({ dev, hostname, port });
const handler = app.getRequestHandler();

// Store connected users: userId -> socketId
const connectedUsers = new Map<string, string>();

app.prepare().then(() => {
	const httpServer = createServer(handler);

	const io = new Server(httpServer, {
		cors: {
			origin: `http://${hostname}:${port}`,
			methods: ['GET', 'POST'],
		},
	});

	// Make io accessible to API routes
	global.io = io;

	// Authenticate every incoming connection via the Clerk JWT supplied in
	// socket.handshake.auth.token — sets socket.data.userId on success.
	io.use(authenticateSocket);

	io.on('connection', (socket) => {
		// userId is guaranteed to be present here; the middleware rejects any
		// connection that does not carry a valid Clerk session token.
		const userId = socket.data.userId as string;

		console.log(`User ${userId} connected with socket ${socket.id}`);
		connectedUsers.set(userId, socket.id);

		// Broadcast online status to everyone else
		socket.broadcast.emit('user-online', { userId });

		// Join conversation room
		socket.on('join-conversation', ({ friendId }: { friendId: string }) => {
			const roomId = [userId, friendId].sort().join('-');
			socket.join(roomId);
			console.log(`User ${userId} joined room: ${roomId}`);
		});

		// Leave conversation room
		socket.on('leave-conversation', ({ friendId }: { friendId: string }) => {
			const roomId = [userId, friendId].sort().join('-');
			socket.leave(roomId);
			console.log(`User ${userId} left room: ${roomId}`);
		});

		// Handle disconnect
		socket.on('disconnect', () => {
			console.log(`User ${userId} disconnected`);
			connectedUsers.delete(userId);

			// Broadcast offline status
			socket.broadcast.emit('user-offline', { userId });
		});
	});

	httpServer
		.once('error', (err) => {
			console.error(err);
			process.exit(1);
		})
		.listen(port, () => {
			console.log(`> Ready on http://${hostname}:${port}`);
			console.log(`> Socket.IO server running`);
		});
});
