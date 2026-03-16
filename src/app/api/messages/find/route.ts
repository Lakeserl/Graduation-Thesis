import {
	InternalServerErrorResponse,
	InvalidResponse,
	MessageDataMapper,
	Response,
	UnauthorizedResponse,
	UserDataMapper,
} from '@/lib/utilities';
import { conversationService } from '@/services/conversation.service';
import { currentUser } from '@clerk/nextjs/server';

// Search conversations by the other user's name (lazy load)
export async function GET(request: Request) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { searchParams } = new URL(request.url);

		// Search query
		const name = searchParams.get('name') ?? '';

		// Limit
		const rawLimit = parseInt(searchParams.get('limit') || '20', 10);
		if (isNaN(rawLimit) || rawLimit <= 0) return InvalidResponse('limit');
		const limit = Math.min(rawLimit, 20);

		// Skip (as Cursor)
		const rawSkip = parseInt(searchParams.get('cursor') || '0', 10);
		if (isNaN(rawSkip) || rawSkip < 0) return InvalidResponse('cursor');
		const skip = rawSkip;

		const conversations = await conversationService.findConversationsByName(
			user.id,
			name,
			{ limit, skip }
		);

		const mappedConversations = conversations.map((msg) => {
			const oppositeUser = msg.user1Id === user.id ? msg.user2 : msg.user1;

			return {
				...UserDataMapper(oppositeUser),
				lastMessage: MessageDataMapper(user.id, msg.lastMessage),
				updatedAt: msg.updatedAt,
			};
		});

		const conversationCount = mappedConversations.length;
		const hasMore = conversationCount === limit;

		return Response({
			conversations: mappedConversations,
			hasMore,
			nextCursor: skip + conversationCount,
		});
	} catch (err) {
		console.error(`Error in GET /api/messages/find:`, err);
		return InternalServerErrorResponse('Failed to search conversations.');
	}
}
