import { verifyToken } from '@clerk/backend';
import { Socket } from 'socket.io';

/**
 * Socket.IO authentication middleware.
 *
 * Expects the client to pass a Clerk session token via the handshake:
 *   socket = io({ auth: { token: '<clerk-session-token>' } })
 *
 * On success, `socket.data.userId` is set to the Clerk user ID (`sub` claim)
 * so all subsequent event handlers can trust it without relying on the client.
 */
export async function authenticateSocket(
	socket: Socket,
	next: (err?: Error) => void
): Promise<void> {
	try {
		const token = socket.handshake.auth?.token as string | undefined;

		if (!token) {
			next(new Error('Authentication error: No token provided'));
			return;
		}

		const payload = await verifyToken(token, {
			secretKey: process.env.CLERK_SECRET_KEY,
		});
		// Attach the verified user ID to the socket so handlers can use it safely
		socket.data.userId = payload.sub;
		next();
	} catch {
		next(new Error('Authentication error: Invalid or expired token'));
	}
}
