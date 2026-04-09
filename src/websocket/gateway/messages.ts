import { GatewayEvent, MessageCreateData } from '../protocol';
import { buildDispatch, emitToUser } from './utils';

/**
 * Notify the receiver that a new message was created in their conversation.
 *
 * Called from: POST /api/messages/[userId]
 */
export function dispatchMessageCreate(
	receiverId: string,
	data: MessageCreateData
): void {
	emitToUser(receiverId, buildDispatch(GatewayEvent.MESSAGE_CREATE, data));
}
