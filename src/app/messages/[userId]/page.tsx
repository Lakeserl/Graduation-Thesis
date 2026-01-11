'use client';

import { MessageBoxChat } from '@/components/ui/features/MessageBoxChat';
import { MessageBoxTitle } from '@/components/ui/features/MessageBoxTitle';
import { useParams } from 'next/navigation';

export default function MessagesUserPage() {
	const params = useParams();
	const receiverId = params.userId as string;

	return (
		<div className="flex flex-col h-full w-full">
			{/* todo: Message Box Title */}
			<div className="px-2 sm:px-6 py-4 border-b border-gray-200">
				<MessageBoxTitle receiverId={receiverId} />
			</div>

			{/* Message Box Content */}
			<MessageBoxChat receiverId={receiverId} />
		</div>
	);
}
