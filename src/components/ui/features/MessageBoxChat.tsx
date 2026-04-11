'use client';

import { useBreakpoint } from '@/hooks/useBreakpoint';
import { useMessages } from '@/hooks/useMessages';
import { useEffect, useRef, useState } from 'react';
import { MessageBoxChatCall } from './MessageBoxComponents/MessageBoxChatCall';
import { MessageBoxChatContent } from './MessageBoxComponents/MessageBoxChatContent';
import { MessageBoxRestrictionBanner } from './MessageBoxRestrictionBanner';

interface MessageBoxChatProps {
	receiverId: string;
}

export function MessageBoxChat({ receiverId }: MessageBoxChatProps) {
	const { isDesktop } = useBreakpoint();

	const {
		messages,
		isLoading,
		hasMore,
		loadMore,
		sendMessage,
		isBlocked,
		isBeBlocked,
	} = useMessages(receiverId);
	const isRestricted = isBlocked || isBeBlocked;

	// Message content state
	const [messageInput, setMessageInput] = useState('');
	const [isSending, setIsSending] = useState(false);

	// Refs for scrolling
	const messagesEndRef = useRef<HTMLDivElement>(null);
	const messagesContainerRef = useRef<HTMLDivElement>(null);
	const shouldAutoScrollRef = useRef(true);
	const isInitialLoadRef = useRef(true);

	// Textarea ref for auto-resizing
	const textareaRef = useRef<HTMLTextAreaElement>(null);

	// Auto-scroll to bottom
	useEffect(() => {
		const container = messagesContainerRef.current;
		if (!container) return;

		// Initial page entry → scroll to bottom once
		if (isInitialLoadRef.current) {
			messagesEndRef.current?.scrollIntoView({ behavior: 'auto' });
			isInitialLoadRef.current = false;
			return;
		}

		// Only auto-scroll if user was already at bottom
		if (shouldAutoScrollRef.current) {
			messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
		}
	}, [messages]);

	// Auto-resize textarea based on content
	const adjustTextareaHeight = () => {
		const textarea = textareaRef.current;
		if (!textarea) return;

		// Reset height to auto to get the correct scrollHeight
		textarea.style.height = 'auto';
		// Set height to scrollHeight (content height)
		textarea.style.height = `${textarea.scrollHeight}px`;
	};

	const handleSendMessage = async (e: React.FormEvent) => {
		e.preventDefault();
		if (!messageInput.trim() || isSending) return;

		setIsSending(true);
		try {
			await sendMessage(messageInput);
			setMessageInput('');

			// Reset textarea height after sending
			if (textareaRef.current) textareaRef.current.style.height = 'auto';
		} catch (error) {
			console.error(error);
		} finally {
			setIsSending(false);
		}
	};

	const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
		// Submit on Enter, allow Shift+Enter for new line
		if (e.key === 'Enter' && !e.shiftKey) {
			e.preventDefault();
			handleSendMessage(e);
		}
	};

	const handleScroll = async () => {
		const container = messagesContainerRef.current;
		if (!container) return;

		const isAtBottom =
			container.scrollHeight - container.scrollTop - container.clientHeight <
			20;

		shouldAutoScrollRef.current = isAtBottom;

		// Load older messages
		if (container.scrollTop === 0 && hasMore && !isLoading) {
			const prevScrollHeight = container.scrollHeight;

			await loadMore();

			requestAnimationFrame(() => {
				const newScrollHeight = container.scrollHeight;
				container.scrollTop = newScrollHeight - prevScrollHeight;
			});
		}
	};

	return (
		<div className="flex flex-col h-full max-h-full overflow-hidden">
			{/* Messages Container */}
			<div
				ref={messagesContainerRef}
				onScroll={handleScroll}
				className="flex-1 overflow-y-auto p-4 space-y-3 custom-scrollbar min-h-0"
			>
				{/* Load More Indicator */}
				{hasMore && (
					<div className="text-center py-2">
						<button
							onClick={loadMore}
							disabled={isLoading}
							className="text-sm text-indigo-600 hover:text-indigo-800 disabled:opacity-50"
						>
							{isLoading ? 'Loading...' : 'Load older messages'}
						</button>
					</div>
				)}

				{/* Loading Initial Messages */}
				{isLoading && messages.length === 0 && (
					<div className="text-center py-8 text-gray-500 animate-pulse">
						Đang tải tin nhắn...
					</div>
				)}

				{/* Empty State */}
				{!isLoading && messages.length === 0 && (
					<div className="text-center py-12">
						<div className="text-5xl mb-4">💬</div>
						<p className="text-gray-500">
							Chưa có tin nhắn. Hãy bắt đầu cuộc trò chuyện!
						</p>
					</div>
				)}

				{/* Start of the conversation */}
				{messages.length > 0 && hasMore === false && (
					<MessageBoxChatContent
						type="SYSTEM"
						message="This is the beginning of the conversation"
					/>
				)}

				{/* Messages */}
				{messages.map((message) => {
					const id = message.id;
					const sentByUser = message.sentByUser ? 'SELF' : 'OPPOSITE';

					if (message.type === 'CALL')
						return (
							<MessageBoxChatCall key={id} type={sentByUser} raw={message} />
						);

					return (
						<MessageBoxChatContent
							key={id}
							type={sentByUser}
							message={message.content}
							createdAt={new Date(message.createdAt)}
						/>
					);
				})}

				<div ref={messagesEndRef} />
			</div>

			{/* Restriction Banner / Message Input */}
			{isRestricted ? (
				<MessageBoxRestrictionBanner userId={receiverId} />
			) : (
				<form
					onSubmit={handleSendMessage}
					className="p-2 border-t border-gray-200 shrink-0"
				>
					<div className="flex gap-2 items-end">
						<textarea
							ref={textareaRef}
							value={messageInput}
							onChange={(e) => {
								setMessageInput(e.target.value);
								adjustTextareaHeight();
							}}
							onKeyDown={handleKeyDown}
							placeholder={`Nhập tin nhắn...${isDesktop ? ' (Shift+Enter để xuống dòng)' : ''}`}
							disabled={isSending}
							rows={1}
							className="flex-1 px-4 py-2 bg-gray-100 rounded-2xl focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:opacity-50 resize-none max-h-22 overflow-y-auto custom-scrollbar"
						/>
						<button
							type="submit"
							disabled={!messageInput.trim() || isSending}
							className="px-6 py-2 bg-indigo-600 text-white rounded-full hover:bg-indigo-700 disabled:opacity-50 disabled:cursor-not-allowed transition"
						>
							{isSending ? 'Đang gửi...' : 'Gửi'}
						</button>
					</div>
				</form>
			)}
		</div>
	);
}
