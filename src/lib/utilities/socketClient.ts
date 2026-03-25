import { io, Socket } from 'socket.io-client';
import { ClientToServerPayload } from '../../websocket/protocol';

let socket: Socket | null = null;

/** Returns the current socket instance (may be null if not yet initialised). */
export function getSocket(): Socket | null {
	return socket;
}

/**
 * Initialises (or re-uses) a Socket.IO connection authenticated with a Clerk
 * session token.
 *
 * The token is sent inside the Socket.IO handshake `auth` payload so the
 * server middleware can verify it before the connection is accepted:
 *   socket.handshake.auth.token
 *
 * Call `disconnectSocket()` first if you need to rotate the token (e.g. after
 * a token refresh).
 */
export function initSocket(token: string): Socket {
	// Reuse an already-connected socket with the same token
	if (socket?.connected) return socket;

	// Tear down any stale socket before creating a fresh one
	if (socket) {
		socket.disconnect();
	}

	socket = io({
		auth: { token },
		// Let the caller (SocketContext) decide when to connect
		autoConnect: false,
	});

	return socket;
}

/** Disconnects and destroys the current socket instance. */
export function disconnectSocket(): void {
	if (socket) {
		socket.disconnect();
		socket = null;
		console.log('[useSocket] disconnected from gateway');
	}
}

/**
 * Send a typed payload to the server gateway.
 * Silently no-ops if the socket is not yet connected.
 */
export function sendGateway(payload: ClientToServerPayload): void {
	socket?.emit('gateway', payload);
}
