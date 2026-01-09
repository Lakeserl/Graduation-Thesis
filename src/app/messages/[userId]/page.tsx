'use client';

import { MessageBoxChat } from '@/components/ui/features/MessageBoxChat';
import { useParams } from 'next/navigation';

export default function MessagesUserPage() {
	const params = useParams();
	const receiverId = params.userId;

	return (
		<div className="flex flex-col h-full w-full">
			{/* todo: Message Box Title */}
			<div className="px-6 py-4 border-b border-gray-200">
				<h2 className="text-xl font-semibold text-gray-800">
					Chat with User ID: {receiverId}
				</h2>
			</div>

			{/* Message Box Content */}
			<MessageBoxChat />
		</div>
	);
}
