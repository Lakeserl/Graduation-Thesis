import next from 'next';
import { createServer } from 'node:http';
import { Server } from 'socket.io';

const dev = process.env.NODE_ENV !== 'production';

console.log(
	`> Running in ${dev ? 'development' : 'production'} mode, starting server...`
);

const hostname = 'localhost';
const port = 3000;
// when using middleware `hostname` and `port` must be provided below
const app = next({ dev, hostname, port });
const handler = app.getRequestHandler();

// Store connected users
const connectedUsers = new Map(); // userId -> socketId
const userSockets = new Map(); // socketId -> userId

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

	io.on('connection', (socket) => {
		console.log(`Client connected: ${socket.id}`);

		// Handle user authentication/join
		socket.on('user-connected', (userId) => {
			console.log(`User ${userId} connected with socket ${socket.id}`);
			connectedUsers.set(userId, socket.id);
			userSockets.set(socket.id, userId);

			// Broadcast user online status to friends
			socket.broadcast.emit('user-online', { userId });
		});

		// Join conversation room
		socket.on('join-conversation', ({ userId, friendId }) => {
			const roomId = [userId, friendId].sort().join('-');
			socket.join(roomId);
			console.log(`User ${userId} joined room: ${roomId}`);
		});

		// Leave conversation room
		socket.on('leave-conversation', ({ userId, friendId }) => {
			const roomId = [userId, friendId].sort().join('-');
			socket.leave(roomId);
			console.log(`User ${userId} left room: ${roomId}`);
		});

		// Handle disconnect
		socket.on('disconnect', () => {
			const userId = userSockets.get(socket.id);
			if (userId) {
				console.log(`User ${userId} disconnected`);
				connectedUsers.delete(userId);
				userSockets.delete(socket.id);

				// Broadcast user offline status
				socket.broadcast.emit('user-offline', { userId });
			}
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
