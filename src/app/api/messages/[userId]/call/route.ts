import {
	InternalServerErrorResponse,
	NoPermissionResponse,
	Response,
	SelfActionNotAllowedResponse,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { callService } from '@/services/call.service';
import { friendshipService } from '@/services/friendship.service';
import { userService } from '@/services/user.service';
import {
	dispatchCallIncoming,
	dispatchCallRejected,
} from '@/websocket/gateway';
import { currentUser } from '@clerk/nextjs/server';
import Constants from '@/lib/constants/Contants';

interface RouteParams {
	userId: string;
}

export async function POST(
	_request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId: receiverId } = await params;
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
				429
			);
		}

		// ── Check if receiver is already in a call ─────────────────────
		const receiverCallId = global.usersInCall?.get(receiverId);
		if (receiverCallId) {
			return Response({ message: 'User is currently in another call.' }, 409);
		}

		// ── Check if caller is already in a call ───────────────────────
		const callerCallId = global.usersInCall?.get(user.id);
		if (callerCallId) {
			return Response({ message: 'You are already in a call.' }, 409);
		}

		// ── Create CallLog + CALL message ──────────────────────────────
		const { callLog } = await callService.initiateCall(user.id, receiverId);

		// ── Get caller info for incoming notification ──────────────────
		const callerInfo = await userService.getUserById(user.id);
		const callerData = {
			userId: user.id,
			firstName: callerInfo?.firstName ?? '',
			lastName: callerInfo?.lastName ?? '',
			avatar: callerInfo?.avatar ?? null,
		};

		// Register both users as "in call" (ringing state)
		global.usersInCall?.set(user.id, callLog.id);
		global.usersInCall?.set(receiverId, callLog.id);
		global.activeCallSessions?.set(callLog.id, {
			callerId: user.id,
			receiverId,
			callerInfo: callerData,
		});

		// ── Auto-miss timer ────────────────────────────────────────────
		const { callRingingTimers } = await import('@/server');
		const timer = setTimeout(async () => {
			callRingingTimers.delete(callLog.id);
			const session = global.activeCallSessions?.get(callLog.id);
			if (!session) return; // Already handled

			global.activeCallSessions?.delete(callLog.id);
			global.usersInCall?.delete(session.callerId);
			global.usersInCall?.delete(session.receiverId);

			await callService.updateCallStatus(callLog.id, 'MISSED' as never);

			// Notify both parties
			dispatchCallRejected(session.callerId, {
				callLogId: callLog.id,
				userId: session.receiverId,
				reason: 'cancelled',
			});
			dispatchCallRejected(session.receiverId, {
				callLogId: callLog.id,
				userId: session.callerId,
				reason: 'cancelled',
			});
		}, Constants.CALL_RINGING_TIMEOUT_MS);
		callRingingTimers.set(callLog.id, timer);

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
