import { HTTPStatusCode } from '@/lib/constants';
import {
	InternalServerErrorResponse,
	NoPermissionResponse,
	Response,
	SelfActionNotAllowedResponse,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { callLogService } from '@/services/callLog.service';
import { friendshipService } from '@/services/friendship.service';
import { userService } from '@/services/user.service';
import { dispatchCallIncoming } from '@/websocket/gateway';
import { isSocketConnected } from '@/websocket/gateway/utils';
import CallManager from '@/websocket/manager/CallManager';
import { currentUser } from '@clerk/nextjs/server';

interface RouteParams {
	userId: string;
	socketId: string;
}

export async function POST(
	_request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId: receiverId, socketId } = await params;
		if (receiverId === user.id) return SelfActionNotAllowedResponse();

		// ── Permission: must be friends ─────────────────────────────────
		const friendship = await friendshipService.isFriend(user.id, receiverId);
		if (!friendship) {
			return NoPermissionResponse();
		}

		// ── Check cooldown (receiver stopped caller) ───────────────────
		const cooldownKey = `${user.id}:${receiverId}`;
		const cooldownExpiry = global.callCooldowns?.get(cooldownKey);
		if (cooldownExpiry && Date.now() < cooldownExpiry) {
			const remaining = Math.ceil((cooldownExpiry - Date.now()) / 1000);
			return Response(
				{
					message: `Call blocked for ${remaining} more seconds.`,
				},
				HTTPStatusCode.TOO_MANY_REQUESTS
			);
		}

		// ── Check if receiver is already in a call ─────────────────────
		const receiverCallId = global.usersInCall?.get(receiverId);
		if (receiverCallId) {
			return Response(
				{ message: 'User is currently in another call.' },
				HTTPStatusCode.CONFLICT
			);
		}

		// ── Check if caller is already in a call ───────────────────────
		const callerCallId = global.usersInCall?.get(user.id);
		if (callerCallId) {
			return Response(
				{ message: 'You are already in a call.' },
				HTTPStatusCode.CONFLICT
			);
		}

		// ── Check if receiver is connected to the gateway ───────────────
		if (!isSocketConnected(socketId)) {
			return Response(
				{ message: 'You are currently unavailable, please reload the page.' },
				HTTPStatusCode.SERVICE_UNAVAILABLE
			);
		}

		// ── Get caller info for incoming notification ──────────────────
		const callerInfo = await userService.getUserById(user.id);
		if (!callerInfo)
			return InternalServerErrorResponse('Caller information not found.');
		const callerData = {
			userId: user.id,
			firstName: callerInfo.firstName,
			lastName: callerInfo.lastName,
			avatar: callerInfo.avatar,
		};

		// ── Create CallLog + CALL message ──────────────────────────────
		const { callLog, message } = await callLogService.initiateCall(
			user.id,
			receiverId
		);

		// ── Store active call session in memory for quick lookup when receiver accepts
		const callManager = new CallManager({
			messageId: message.id,
			callId: callLog.id,
			callerId: user.id,
			callerSocketId: socketId,
			receiverId,
		});
		global.activeCallSessions.set(callLog.id, callManager);
		global.usersInCall.set(user.id, callLog.id);
		global.usersInCall.set(receiverId, callLog.id);

		// ── Notify receiver via WebSocket ──────────────────────────────
		dispatchCallIncoming(receiverId, {
			callLogId: callLog.id,
			caller: callerData,
		});

		return Response({
			callLogId: callLog.id,
		});
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call:', err);
		return InternalServerErrorResponse('Failed to initiate call.');
	}
}
