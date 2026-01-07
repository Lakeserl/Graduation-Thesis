import {
	InternalServerErrorResponse,
	InvalidResponse,
	MessageDataMapper,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { conversationService } from '@/services/conversation.service';
import { currentUser } from '@clerk/nextjs/server';

// todo: test this route and see if it works correctly
// Fetch conversations for the current user
export async function GET(request: Request) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		// Get pagination parameters from query string
		const { searchParams } = new URL(request.url);

		// Limit
		const rawLimit = parseInt(searchParams.get('limit') || '20', 10);
		if (isNaN(rawLimit) || rawLimit <= 0) return InvalidResponse('limit');
		const limit = Math.min(rawLimit, 20); // Enforce maximum limit
		// Skip (as Cursor)
		const rawSkip = parseInt(searchParams.get('cursor') || '0', 10);
		if (isNaN(rawSkip) || rawSkip < 0) return InvalidResponse('cursor');
		const skip = rawSkip;

		const conversations = await conversationService.getConversations(user.id, {
			limit,
			skip,
		});

		const mappedConversations = conversations.map((msg) => {
			/**
			 * Determine the opposite user in the conversation
			 * so we only need to return their info without
			 * returning the current user's info.
			 */
			const oppositeUser = msg.user1Id === user.id ? msg.user2 : msg.user1;

			return {
				userId: oppositeUser.userId,
				firstName: oppositeUser.firstName,
				lastName: oppositeUser.lastName,
				avatar: oppositeUser.avatar,
				lastMessage: MessageDataMapper(user.id, msg.lastMessage),
				updatedAt: msg.updatedAt,
			};
		});

		// Reverse to show oldest first
		const reversedConversations = mappedConversations.reverse();

		// Check if there are more messages
		const hasMore = conversations.length === limit;

		return Response({
			conversations: reversedConversations,
			hasMore,
			nextCursor: limit,
		});
	} catch {
		return InternalServerErrorResponse('Failed to fetch messages.');
	}
}
