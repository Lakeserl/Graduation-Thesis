import {
	FriendBlockData,
	FriendRemoveData,
	FriendRequestAcceptData,
	FriendRequestCancelData,
	FriendRequestCreateData,
	FriendRequestRejectData,
	FriendUnblockData,
	GatewayEvent,
} from '../protocol';
import { buildDispatch, emitToUser } from './utils';

/**
 * Notify the target user they received a new friend request.
 *
 * Called from: POST /api/friends/request
 */
export function dispatchFriendRequestCreate(
	receiverId: string,
	data: FriendRequestCreateData
): void {
	emitToUser(
		receiverId,
		buildDispatch(GatewayEvent.FRIEND_REQUEST_CREATE, data)
	);
}

/**
 * Notify the original sender that their friend request was accepted.
 *
 * Called from: POST /api/friends/accept
 */
export function dispatchFriendRequestAccept(
	originalSenderId: string,
	data: FriendRequestAcceptData
): void {
	emitToUser(
		originalSenderId,
		buildDispatch(GatewayEvent.FRIEND_REQUEST_ACCEPT, data)
	);
}

/**
 * Notify the original sender that their friend request was rejected.
 *
 * Called from: POST /api/friends/reject
 */
export function dispatchFriendRequestReject(
	originalSenderId: string,
	data: FriendRequestRejectData
): void {
	emitToUser(
		originalSenderId,
		buildDispatch(GatewayEvent.FRIEND_REQUEST_REJECT, data)
	);
}

/**
 * Notify the receiver that the sender cancelled their pending request.
 *
 * Called from: POST /api/friends/cancel
 */
export function dispatchFriendRequestCancel(
	receiverId: string,
	data: FriendRequestCancelData
): void {
	emitToUser(
		receiverId,
		buildDispatch(GatewayEvent.FRIEND_REQUEST_CANCEL, data)
	);
}

/**
 * Notify a user that a friend removed them.
 *
 * Called from: POST /api/friends/remove
 */
export function dispatchFriendRemove(
	removedUserId: string,
	data: FriendRemoveData
): void {
	emitToUser(removedUserId, buildDispatch(GatewayEvent.FRIEND_REMOVE, data));
}

/**
 * Notify the blocked user that they have been blocked.
 *
 * Called from: POST /api/friends/blocks
 */
export function dispatchFriendBlock(
	blockedUserId: string,
	data: FriendBlockData
): void {
	emitToUser(blockedUserId, buildDispatch(GatewayEvent.FRIEND_BLOCK, data));
}

/**
 * Notify the previously-blocked user that they have been unblocked.
 *
 * Called from: DELETE /api/friends/blocks
 */
export function dispatchFriendUnblock(
	unblockedUserId: string,
	data: FriendUnblockData
): void {
	emitToUser(unblockedUserId, buildDispatch(GatewayEvent.FRIEND_UNBLOCK, data));
}
