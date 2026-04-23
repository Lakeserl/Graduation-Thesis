import { HTTPStatusCode } from '@/lib/constants';
import {
	InternalServerErrorResponse,
	NoPermissionResponse,
	penaltyDurationKey,
	RequiredResponse,
	Response,
	SelfActionNotAllowedResponse,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { callLogService } from '@/services/callLog.service';
import { friendshipService } from '@/services/friendship.service';
import { userService } from '@/services/user.service';
import {
	dispatchCallIncoming,
	dispatchMessageCreate,
} from '@/websocket/gateway';
import { isSocketConnected } from '@/websocket/gateway/utils';
import CallManager from '@/websocket/manager/CallManager';
import { currentUser } from '@clerk/nextjs/server';

interface RouteParams {
	userId: string;
}

interface RequestBody {
	socketId: string;
}

export async function POST(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId: receiverId } = await params;
		if (receiverId === user.id) return SelfActionNotAllowedResponse();

		const { socketId } = (await request.json()) as RequestBody;
		if (!socketId) return RequiredResponse('socketId');

		// ── Check if current user is connected to the gateway ──────────
		if (!isSocketConnected(socketId)) {
			return Response(
				{ message: 'You are currently unavailable, please reload the page.' },
				HTTPStatusCode.SERVICE_UNAVAILABLE
			);
		}

		// ── Check cooldown (receiver stopped caller) ───────────────────
		const cooldownKey = penaltyDurationKey(user.id, receiverId);
		const cooldownExpiry = global.callCooldowns.get(cooldownKey);
		if (cooldownExpiry && Date.now() < cooldownExpiry) {
			const remaining = Math.ceil((cooldownExpiry - Date.now()) / (60 * 1000));
			return Response(
				{
					message: `Call blocked for ${remaining} more minutes.`,
				},
				HTTPStatusCode.TOO_MANY_REQUESTS
			);
		}

		// ── Permission: must be friends ─────────────────────────────────
		const friendship = await friendshipService.isFriend(user.id, receiverId);
		if (!friendship) {
			return NoPermissionResponse();
		}

		// ── Check if receiver is already in a call ─────────────────────
		const receiverCallId = global.usersInCall.get(receiverId);
		if (receiverCallId) {
			return Response(
				{ message: 'User is currently in another call.' },
				HTTPStatusCode.CONFLICT
			);
		}

		// ── Check if caller is already in a call ───────────────────────
		const callerCallId = global.usersInCall.get(user.id);
		if (callerCallId) {
			return Response(
				{ message: 'You are already in a call.' },
				HTTPStatusCode.CONFLICT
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
		const { callLog, message: newMessage } = await callLogService.initiateCall(
			user.id,
			receiverId
		);

		// ── Store active call session in memory for quick lookup when receiver accepts
		const callManager = new CallManager({
			messageId: newMessage.id,
			callId: callLog.id,
			callerData: callerData,
			callerSocketId: socketId,
			receiverId,
			startedAt: callLog.startedAt,
		});
		global.activeCallSessions.set(callLog.id, callManager);

		// ── Notify receiver via WebSocket ──────────────────────────────
		dispatchCallIncoming(receiverId, {
			callLogId: callLog.id,
			caller: callerData,
		});

		const eventPayload = {
			id: newMessage.id,
			senderId: user.id,
			receiverId,
			content: '',
			type: 'CALL',
			createdAt: newMessage.createdAt.toISOString(),
			metadata: JSON.stringify({
				startedAt: callLog.startedAt.toISOString(),
				endedAt: null,
				status: 'MISSED',
			}),
		};
		// Emit MESSAGE_CREATE to the receiver in real time
		dispatchMessageCreate(receiverId, eventPayload);
		// Also emit to the sender's other open clients (same user, different tab).
		// The receiving client deduplicates by message id so there is no double-add.
		dispatchMessageCreate(user.id, eventPayload);

		return Response({
			callLogId: callLog.id,
		});
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call:', err);
		return InternalServerErrorResponse('Failed to initiate call.');
	}
}
