/**
 * Low-level gateway emit primitives.
 *
 * These are intentionally NOT re-exported from the barrel (index.ts).
 * Domain files (messages.ts, friendship.ts, …) import them directly.
 * This keeps the public API clean — callers always use named dispatch helpers.
 */

import {
	DispatchPayload,
	GatewayOpcode,
	ServerToClientPayload,
} from '../protocol';

/**
 * Emit a typed payload to a single user's personal room.
 * Every user joins `socket.join(userId)` on connect, so this reliably
 * reaches them without a userId → socketId lookup map.
 *
 * Silently no-ops if the gateway server has not been initialised yet.
 */
export function emitToUser(
	userId: string,
	payload: ServerToClientPayload
): void {
	global.io?.to(userId).emit('gateway', payload);
}

/**
 * Broadcast a typed payload to every connected socket.
 * Pass `exceptUserId` to exclude one specific user's room (e.g. the sender).
 *
 * Silently no-ops if the gateway server has not been initialised yet.
 */
export function broadcast(
	payload: ServerToClientPayload,
	exceptUserId?: string
): void {
	if (!global.io) return;
	if (exceptUserId) {
		global.io.except(exceptUserId).emit('gateway', payload);
	} else {
		global.io.emit('gateway', payload);
	}
}

/**
 * Emit a typed payload to a specific socket ID.
 * Use this for connection-specific messages that shouldn't be broadcast to all of a user's devices.
 */
export function emitToSocket(
	socketId: string,
	payload: ServerToClientPayload
): void {
	const socket = global.io?.sockets.sockets.get(socketId);
	if (socket) {
		socket.emit('gateway', payload);
	}
}

/**
 * Build a fully-typed DISPATCH payload `{ op: 0, t, d }`.
 * Domain helpers use this so they never manually spell out the op code.
 */
export function buildDispatch<E extends DispatchPayload['t']>(
	event: E,
	data: Extract<DispatchPayload, { t: E }>['d']
): Extract<DispatchPayload, { t: E }> {
	return {
		op: GatewayOpcode.DISPATCH,
		t: event,
		d: data,
	} as Extract<DispatchPayload, { t: E }>;
}

/**
 * Check if the current socket id is still connected to the gateway.
 */
export function isSocketConnected(socketId: string): boolean {
	return global.io?.sockets.sockets.has(socketId) ?? false;
}
