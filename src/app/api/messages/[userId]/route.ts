import Constants from '@/lib/constants/Contants';
import {
	BadRequestResponse,
	CannotBeEmptyResponse,
	InternalServerErrorResponse,
	InvalidResponse,
	InvalidTypeResponse,
	MessageDataMapper,
	NoPermissionResponse,
	Response,
	SelfActionNotAllowedResponse,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { friendshipService } from '@/services/friendship.service';
import { messageService } from '@/services/message.service';
import { dispatchMessageCreate } from '@/websocket/gateway';
import { currentUser } from '@clerk/nextjs/server';
import { FriendshipStatus } from '../../../../../.prisma/generated';

interface RouteParams {
	userId: string;
}

export async function GET(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId } = await params;
		if (userId === user.id) return SelfActionNotAllowedResponse();

		// Get pagination parameters from query string
		const { searchParams } = new URL(request.url);

		// Cursor-based pagination
		const cursor = searchParams.get('cursor');
		// Limit
		const rawLimit = parseInt(searchParams.get('limit') || '50', 10);
		if (isNaN(rawLimit) || rawLimit <= 0) return InvalidResponse('limit');
		const limit = Math.min(rawLimit, 50); // Enforce maximum limit

		const messages = await messageService.getMessagesBetweenUsersByCursor(
			user.id,
			userId,
			{
				limit,
				cursor: cursor || undefined,
			}
		);

		const mappedMessages = messages.map((msg) =>
			MessageDataMapper(user.id, msg)
		);

		// Reverse to show oldest first
		const reversedMessages = mappedMessages.reverse();

		// Check if there are more messages
		const messageCount = reversedMessages.length;
		const hasMore = messageCount === limit;

		return Response({
			messages: reversedMessages,
			hasMore,
			nextCursor: hasMore ? (reversedMessages[0]?.id ?? null) : null,
		});
	} catch (err) {
		console.error(`Error in GET /api/messages/[userId]:`, err);
		return InternalServerErrorResponse('Failed to fetch messages.');
	}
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

		const reqPayload = await request.json().catch((e) => e);
		if (reqPayload instanceof Error) return BadRequestResponse();
		const { content, type = 'TEXT' } = reqPayload;

		if (typeof content !== 'string')
			return InvalidTypeResponse('content', 'string');
		if (content.trim().length === 0) return CannotBeEmptyResponse('content');

		if (content.length > Constants.MAX_MESSAGE_LENGTH)
			return InvalidResponse(
				`Content exceeds maximum length of ${Constants.MAX_MESSAGE_LENGTH} characters.`
			);

		// Check if there is block relationship between sender and receiver
		const isBlocked = await friendshipService.getFriendshipStatus(
			user.id,
			receiverId
		);
		if (isBlocked?.status === FriendshipStatus.BLOCKED)
			return NoPermissionResponse();

		const newMessage = await messageService.createMessage({
			content,
			type,
			senderId: user.id,
			receiverId,
		});

		// Emit MESSAGE_CREATE to the receiver in real time
		dispatchMessageCreate(receiverId, {
			id: newMessage.id,
			senderId: user.id,
			receiverId,
			content,
			type,
			createdAt: newMessage.createdAt.toISOString(),
			metadata: '',
		});

		// Also emit to the sender's other open clients (same user, different tab).
		// The receiving client deduplicates by message id so there is no double-add.
		dispatchMessageCreate(user.id, {
			id: newMessage.id,
			senderId: user.id,
			receiverId,
			content,
			type,
			createdAt: newMessage.createdAt.toISOString(),
			metadata: '',
		});

		return Response({
			...newMessage,
		});
	} catch (err) {
		console.error(`Error in POST /api/messages/[userId]:`, err);
		return InternalServerErrorResponse('Failed to send message.');
	}
}
