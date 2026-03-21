import { Message } from '@/redux/messages/MessagesSlice';
import { useState } from 'react';

interface MessageBoxChatContentProps {
	type: 'SELF' | 'OPPOSITE' | 'SYSTEM';
	message: string | null;
	createdAt?: Date;
	raw?: Message;
}

export function MessageBoxChatContent({
	type,
	message,
	createdAt,
	raw,
}: MessageBoxChatContentProps) {
	const [expanded, setExpanded] = useState(false);
	const [hovered, setHovered] = useState(false);

	let messagePos = '';
	let messageStyle = '';
	let messageTimeStyle = '';

	switch (type) {
		case 'SELF':
			messagePos = 'justify-end';
			messageStyle = 'bg-indigo-600 text-white';
			messageTimeStyle = 'text-indigo-200 mt-1';
			break;
		case 'OPPOSITE':
			messagePos = 'justify-start';
			messageStyle = 'bg-gray-200 text-gray-900';
			messageTimeStyle = 'text-gray-500 mt-1';
			break;
		case 'SYSTEM':
			messagePos = 'justify-center';
			messageStyle = 'text-gray-500 italic bg-transparent';
			messageTimeStyle = 'text-gray-400 text-center';
			break;
	}

	const messageTime = new Date(createdAt ?? 0).toLocaleTimeString([], {
		hour: '2-digit',
		minute: '2-digit',
	});

	const messageFullDate = new Date(createdAt ?? 0).toLocaleString([], {
		year: 'numeric',
		month: 'short',
		day: 'numeric',
		hour: '2-digit',
		minute: '2-digit',
	});

	const showFull = expanded || hovered;

	return (
		<div className={`flex ${messagePos}`}>
			<div className={`max-w-[70%] rounded-2xl px-4 py-2 ${messageStyle}`}>
				<p className="text-sm sm:text-base whitespace-pre-wrap wrap-break-word">
					{message}
				</p>
				{createdAt && (
					<p
						className={`${messageTimeStyle} text-xs cursor-pointer select-none transition-all duration-150`}
						onMouseEnter={() => setHovered(true)}
						onMouseLeave={() => setHovered(false)}
						onClick={() => setExpanded((prev) => !prev)}
						title={expanded ? 'Click to collapse' : 'Click to pin full date'}
					>
						{showFull ? messageFullDate : messageTime}
					</p>
				)}
			</div>
		</div>
	);
}
